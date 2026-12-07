"""Trusted local demo store. No approval-issuing tool is exposed through MCP."""
import hashlib
import json
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_HOME = ROOT / ".runtime" / "maintenance"


def fingerprint(draft):
    payload = {key: draft[key] for key in ("equipment_id", "title", "description")}
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


class MaintenanceStore:
    def __init__(self, home=DEFAULT_HOME):
        self.home = Path(home)
        self.db_path = self.home / "maintenance.sqlite3"

    def bootstrap(self):
        """Create isolated, explicitly fictional demo data once. Never reset tickets."""
        self.home.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS users (
                    user_id TEXT PRIMARY KEY, credential_hash TEXT NOT NULL,
                    can_write INTEGER NOT NULL, equipment_id TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS history (
                    id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, date TEXT NOT NULL,
                    summary TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS approvals (
                    token_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL,
                    content_hash TEXT NOT NULL, expires REAL NOT NULL, ticket_id TEXT);
                CREATE TABLE IF NOT EXISTS tickets (
                    id TEXT PRIMARY KEY, equipment_id TEXT NOT NULL, title TEXT NOT NULL,
                    description TEXT NOT NULL, status TEXT NOT NULL, created_by TEXT NOT NULL,
                    created_at REAL NOT NULL, content_hash TEXT NOT NULL,
                    UNIQUE(created_by, content_hash));
                CREATE TABLE IF NOT EXISTS audit (
                    id INTEGER PRIMARY KEY, event TEXT NOT NULL, user_id TEXT NOT NULL,
                    reference TEXT NOT NULL, timestamp REAL NOT NULL);
            ''')
            for user, write, equipment in [
                ("technicien-demo", 1, "PACIFIC-01"),
                ("lecteur-demo", 0, "PACIFIC-01"),
                ("autre-technicien", 1, "PACIFIC-02"),
            ]:
                if not db.execute("SELECT 1 FROM users WHERE user_id=?", (user,)).fetchone():
                    credential = secrets.token_urlsafe(32)
                    db.execute("INSERT INTO users VALUES (?,?,?,?)", (
                        user, self.digest(credential), write, equipment))
                    (self.home / f"{user}.key").write_text(credential, encoding="utf-8")
            db.executemany("INSERT OR IGNORE INTO history VALUES (?,?,?,?)", [
                ("DEMO-INT-001", "PACIFIC-01", "2026-11-10", "Donnée fictive : contrôle visuel du panneau, observation consignée sans diagnostic."),
                ("DEMO-INT-002", "PACIFIC-01", "2026-11-24", "Donnée fictive : entretien périodique enregistré par un technicien."),
            ])

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def digest(value):
        return hashlib.sha256(value.encode()).hexdigest()

    def credential(self, user):
        # User is a trusted host-side selection, never a path supplied by a tool.
        with self.connect() as db:
            if not db.execute("SELECT 1 FROM users WHERE user_id=?", (user,)).fetchone():
                raise PermissionError("Utilisateur inconnu.")
        return (self.home / f"{user}.key").read_text(encoding="utf-8")

    def authenticate(self, credential):
        with self.connect() as db:
            row = db.execute("SELECT user_id FROM users WHERE credential_hash=?",
                             (self.digest(credential),)).fetchone()
        if not row:
            raise PermissionError("Identité MCP non autorisée.")
        return row["user_id"]

    def authorize(self, db, user, equipment_id, write=False):
        row = db.execute("SELECT * FROM users WHERE user_id=?", (user,)).fetchone()
        if not row or row["equipment_id"] != equipment_id or (write and not row["can_write"]):
            raise PermissionError("Accès refusé pour cet utilisateur ou cet équipement.")

    def get_history(self, user, equipment_id):
        with self.connect() as db:
            self.authorize(db, user, equipment_id)
            return [dict(row) for row in db.execute(
                "SELECT * FROM history WHERE equipment_id=? ORDER BY date DESC", (equipment_id,))]

    def get_tickets(self, user, equipment_id):
        with self.connect() as db:
            self.authorize(db, user, equipment_id)
            return [dict(row) for row in db.execute(
                "SELECT id,equipment_id,title,description,status,created_by,created_at FROM tickets "
                "WHERE equipment_id=? AND status='open' ORDER BY created_at DESC", (equipment_id,))]

    @staticmethod
    def validate(draft):
        for key, limit in [("equipment_id", 80), ("title", 160), ("description", 12000)]:
            value = draft.get(key)
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                raise ValueError(f"Champ invalide : {key} (1 à {limit} caractères).")

    def issue_approval(self, user, draft, *, ttl=600):
        """Trusted UI calls this ONLY after explicit confirmation of the displayed draft."""
        self.validate(draft)
        token = secrets.token_urlsafe(32)
        with self.connect() as db:
            self.authorize(db, user, draft["equipment_id"], write=True)
            db.execute("INSERT INTO approvals VALUES (?,?,?,?,NULL)",
                       (self.digest(token), user, fingerprint(draft), time.time() + ttl))
            db.execute("INSERT INTO audit(event,user_id,reference,timestamp) VALUES (?,?,?,?)",
                       ("human_approval", user, fingerprint(draft), time.time()))
        return token

    def create_ticket(self, user, draft, approval_token):
        self.validate(draft)
        content_hash = fingerprint(draft)
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            self.authorize(db, user, draft["equipment_id"], write=True)
            approval = db.execute("SELECT * FROM approvals WHERE token_hash=?",
                                  (self.digest(approval_token),)).fetchone()
            if not approval or approval["user_id"] != user or approval["content_hash"] != content_hash:
                raise PermissionError("Approbation absente, invalide ou différente du contenu approuvé.")
            if approval["ticket_id"]:
                ticket_id = approval["ticket_id"]
            else:
                if approval["expires"] < time.time():
                    raise PermissionError("Approbation expirée. Une nouvelle validation est nécessaire.")
                existing = db.execute("SELECT id FROM tickets WHERE created_by=? AND content_hash=?",
                                      (user, content_hash)).fetchone()
                ticket_id = existing["id"] if existing else "DEMO-TKT-" + uuid4().hex[:12]
                if not existing:
                    db.execute("INSERT INTO tickets VALUES (?,?,?,?,?,?,?,?)", (
                        ticket_id, draft["equipment_id"], draft["title"], draft["description"],
                        "open", user, time.time(), content_hash))
                    db.execute("INSERT INTO audit(event,user_id,reference,timestamp) VALUES (?,?,?,?)",
                               ("ticket_created", user, ticket_id, time.time()))
                db.execute("UPDATE approvals SET ticket_id=? WHERE token_hash=?",
                           (ticket_id, self.digest(approval_token)))
            return dict(db.execute("SELECT id,equipment_id,title,description,status,created_by,created_at "
                                   "FROM tickets WHERE id=?", (ticket_id,)).fetchone())
