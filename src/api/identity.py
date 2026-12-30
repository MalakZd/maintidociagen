"""Association entre comptes de messagerie et identités applicatives, gérée côté serveur.

Administration, sur la machine hôte uniquement :
    python -m src.api.identity code technicien-demo
    python -m src.api.identity liste
    python -m src.api.identity revoquer telegram:123456
"""
import argparse
from contextlib import contextmanager
import hashlib
from pathlib import Path
import re
import secrets
import sqlite3
import time

from src.access import USER_GROUPS
from src.config import RUNTIME

EXTERNAL_ID = re.compile(r"(telegram|web):[A-Za-z0-9_-]{1,40}")
CODE_TTL = 24 * 3600
MAX_FAILURES = 5
FAILURE_WINDOW = 3600


class IdentityStore:
    def __init__(self, home=RUNTIME / "identity"):
        self.path = Path(home) / "identity.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS accounts (
                    external_id TEXT PRIMARY KEY, user_id TEXT NOT NULL, linked_at REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS codes (
                    code_hash TEXT PRIMARY KEY, user_id TEXT NOT NULL, expires REAL NOT NULL);
                CREATE TABLE IF NOT EXISTS failures (external_id TEXT NOT NULL, timestamp REAL NOT NULL);
            """)

    @contextmanager
    def connect(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            with db:
                yield db
        finally:
            db.close()

    @staticmethod
    def digest(code):
        return hashlib.sha256(code.strip().upper().encode()).hexdigest()

    def issue_code(self, user):
        if user not in USER_GROUPS:
            raise ValueError("Utilisateur inconnu.")
        code = secrets.token_hex(8).upper()
        with self.connect() as db:
            db.execute("INSERT INTO codes VALUES (?,?,?)", (self.digest(code), user, time.time() + CODE_TTL))
        return code

    def link(self, external_id, code):
        """Consomme un code à usage unique. Les échecs répétés d'un compte sont bloqués pendant une heure."""
        if not EXTERNAL_ID.fullmatch(external_id):
            raise PermissionError("Compte externe invalide.")
        now = time.time()
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM failures WHERE timestamp < ?", (now - FAILURE_WINDOW,))
            failures = db.execute("SELECT COUNT(*) FROM failures WHERE external_id=?", (external_id,)).fetchone()[0]
            row = None
            if failures < MAX_FAILURES:
                row = db.execute("DELETE FROM codes WHERE code_hash=? AND expires>=? RETURNING user_id",
                                 (self.digest(code), now)).fetchone()
            if row:
                db.execute("INSERT OR REPLACE INTO accounts VALUES (?,?,?)", (external_id, row[0], now))
                return row[0]
            db.execute("INSERT INTO failures VALUES (?,?)", (external_id, now))
        raise PermissionError("Code invalide, expiré ou trop de tentatives.")

    def resolve(self, external_id):
        with self.connect() as db:
            row = db.execute("SELECT user_id FROM accounts WHERE external_id=?", (external_id,)).fetchone()
        return row[0] if row else None

    def revoke(self, external_id):
        with self.connect() as db:
            return db.execute("DELETE FROM accounts WHERE external_id=?", (external_id,)).rowcount > 0

    def accounts(self):
        with self.connect() as db:
            return db.execute("SELECT external_id,user_id FROM accounts ORDER BY linked_at").fetchall()


def main():
    parser = argparse.ArgumentParser(description="Identités MAINTiDOC")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("code", help="créer un code d'association").add_argument("user", choices=sorted(USER_GROUPS))
    commands.add_parser("liste", help="afficher les comptes associés")
    commands.add_parser("revoquer", help="dissocier un compte").add_argument("external_id")
    args = parser.parse_args()
    store = IdentityStore()
    if args.command == "code":
        print(f"Dans le bot, envoyer : /start {store.issue_code(args.user)}")
        print("Code valable 24 h, utilisable une seule fois.")
    elif args.command == "liste":
        for external_id, user in store.accounts():
            print(f"{external_id} -> {user}")
    else:
        print("Compte dissocié." if store.revoke(args.external_id) else "Compte inconnu.")


if __name__ == "__main__":
    main()
