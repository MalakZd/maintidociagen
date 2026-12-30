"""API MAINTiDOC. Le client transmet un compte externe ; l'API décide de l'identité et des droits.

    python -m uvicorn src.api.main:create_app --factory --host 127.0.0.1 --port 8000
"""
from collections import defaultdict, deque
from dataclasses import dataclass
import hmac
import json
import logging
import os
import secrets
from threading import BoundedSemaphore, Lock
import time
from typing import Annotated

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from src.access import allowed_sources, documents
from src.agent.photo import MAX_PHOTO_MB, InvalidPhoto
from src.api import assistant
from src.api.identity import IdentityStore
from src.config import ROOT, RUNTIME, number
from src.maintenance.client import MaintenanceClient
from src.maintenance.store import MaintenanceStore, fingerprint
from src.maintenance.workflow import MaintenanceWorkflow

LOGGER = logging.getLogger("maintidoc.api")
DRAFT_TTL = 1800
LAST_ANSWER_TTL = 1800
MAX_BODY = (MAX_PHOTO_MB + 1) * 1024 * 1024
MAX_WAITING = 3  # une demande en cours et deux en attente


class LinkRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=1000)


class DraftRequest(BaseModel):
    equipment_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=160)
    description: str = Field(min_length=1, max_length=3000)
    attach_last_answer: bool = True


class Approval(BaseModel):
    content_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


@dataclass
class Draft:
    identifier: str
    workflow: MaintenanceWorkflow
    expires: float
    lock: Lock


class Quota:
    """Limite horaire par utilisateur et file d'attente courte pour le modèle local."""

    def __init__(self, per_hour):
        self.per_hour = per_hour
        self.calls = defaultdict(deque)
        self.lock = Lock()
        self.waiting = BoundedSemaphore(MAX_WAITING)
        self.model = Lock()

    def run(self, user, action):
        if not self.waiting.acquire(blocking=False):
            raise HTTPException(503, "Le service traite déjà plusieurs demandes. Réessayez dans quelques minutes.")
        try:
            with self.lock:
                calls, now = self.calls[user], time.monotonic()
                while calls and calls[0] < now - 3600:
                    calls.popleft()
                if len(calls) >= self.per_hour:
                    raise HTTPException(429, "Quota horaire atteint. Réessayez plus tard.")
                calls.append(now)
            with self.model:
                return action()
        finally:
            self.waiting.release()


def _model_errors(action):
    from httpx import ConnectError, TimeoutException
    try:
        return action()
    except InvalidPhoto as exc:
        raise HTTPException(422, str(exc)) from None
    except TimeoutException:
        raise HTTPException(504, "Le modèle n’a pas répondu dans le délai prévu.") from None
    except (ConnectError, ConnectionError):
        raise HTTPException(503, "Le modèle local est indisponible.") from None


def create_app(*, service_key=None, runtime=RUNTIME, quota_per_hour=None):
    service_key = service_key or os.environ.get("MAINTIDOC_SERVICE_KEY", "")
    if len(service_key) < 32:
        raise RuntimeError("MAINTIDOC_SERVICE_KEY doit contenir au moins 32 caractères (voir .env.example).")
    identities = IdentityStore(runtime / "identity")
    maintenance = MaintenanceStore(runtime / "maintenance")
    maintenance.bootstrap()
    quota = Quota(quota_per_hour or number("MAINTIDOC_QUOTA_PER_HOUR", 20))
    drafts: dict[str, Draft] = {}
    last_answers: dict[str, tuple[float, str]] = {}

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    app = FastAPI(title="MAINTiDOC", version="4.0", docs_url=None, redoc_url=None, openapi_url=None)

    @app.middleware("http")
    async def limits_and_log(request: Request, call_next):
        started = time.perf_counter()
        length = request.headers.get("content-length", "")
        if request.method == "POST" and not length.isdigit():
            response = JSONResponse({"detail": "Taille de la requête absente."}, 411)
        elif length.isdigit() and int(length) > MAX_BODY:
            response = JSONResponse({"detail": f"Choisissez une photo de {MAX_PHOTO_MB} Mo maximum."}, 413)
        else:
            try:
                response = await call_next(request)
            except Exception as exc:
                # Le type d'erreur suffit au diagnostic ; son message peut contenir des données.
                LOGGER.error(json.dumps({"event": "error", "type": type(exc).__name__}))
                response = JSONResponse({"detail": "Service momentanément indisponible."}, 500)
        route = request.scope.get("route")
        LOGGER.info(json.dumps({
            "event": "request", "method": request.method, "route": getattr(route, "path", "inconnue"),
            "status": response.status_code, "user": getattr(request.state, "user", None),
            "ms": round((time.perf_counter() - started) * 1000)}))
        return response

    def service(authorization: Annotated[str, Header()] = ""):
        if not hmac.compare_digest(authorization.encode(), f"Bearer {service_key}".encode()):
            raise HTTPException(401, "Client non autorisé.")

    def current_user(request: Request, _: Annotated[None, Depends(service)],
                     x_external_user: Annotated[str, Header()] = ""):
        user = identities.resolve(x_external_user)
        if not user:
            raise HTTPException(403, "Compte non associé. Demandez un code à l’administrateur, puis envoyez /start CODE.")
        request.state.user = user
        return user

    User = Annotated[str, Depends(current_user)]

    def equipment_access(user, equipment_id, write=False):
        try:
            with maintenance.connect() as db:
                maintenance.authorize(db, user, equipment_id, write=write)
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from None

    def mcp(user, tool, equipment_id):
        equipment_access(user, equipment_id)
        try:
            return MaintenanceClient(maintenance, user).call(tool, {"equipment_id": equipment_id})
        except RuntimeError as exc:
            raise HTTPException(403, str(exc)) from None

    def owned_draft(user, identifier):
        draft = drafts.get(user)
        if not draft or draft.identifier != identifier or draft.expires < time.time():
            raise HTTPException(404, "Brouillon introuvable ou expiré. Préparez un nouveau ticket.")
        return draft

    def remember(user, question, reply):
        if reply.answer:
            pages = ", ".join(f"{c.source} p.{c.page}" for c in reply.citations)
            text = f"Question : {question}\n{reply.answer}\nSources : {pages}"
            last_answers[user] = (time.time() + LAST_ANSWER_TTL, text[:6000])
        return reply

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.post("/v1/link", dependencies=[Depends(service)])
    def link(body: LinkRequest, x_external_user: Annotated[str, Header()] = ""):
        try:
            return {"user": identities.link(x_external_user, body.code)}
        except PermissionError as exc:
            raise HTTPException(403, str(exc)) from None

    @app.get("/v1/me")
    def me(user: User):
        with maintenance.connect() as db:
            row = db.execute("SELECT equipment_id,can_write FROM users WHERE user_id=?", (user,)).fetchone()
        registry = documents()
        return {"user": user, "equipment_id": row["equipment_id"], "can_create_ticket": bool(row["can_write"]),
                "documents": [{"source": name, "title": registry[name]["title"]} for name in allowed_sources(user)]}

    @app.post("/v1/ask")
    def ask(body: Question, user: User):
        question = body.question.strip()
        if not question:
            raise HTTPException(422, "Saisissez une question.")
        return remember(user, question, quota.run(
            user, lambda: _model_errors(lambda: assistant.ask(user, question))))

    @app.post("/v1/analyze")
    def analyze(user: User, photo: Annotated[UploadFile, File()],
                question: Annotated[str, Form(min_length=1, max_length=1000)]):
        content = photo.file.read(MAX_PHOTO_MB * 1024 * 1024 + 1)
        return remember(user, question, quota.run(
            user, lambda: _model_errors(lambda: assistant.analyze(user, question.strip(), content))))

    @app.get("/v1/documents/{source}/pages/{page}")
    def document_page(source: str, page: int, user: User):
        # Même réponse pour un document interdit et un document inexistant.
        path = ROOT / "data" / "pdfs" / f"{source}.pdf"
        if source not in allowed_sources(user) or not path.is_file():
            raise HTTPException(404, "Page introuvable.")
        import pymupdf
        with pymupdf.open(path) as pdf:
            if not 1 <= page <= len(pdf):
                raise HTTPException(404, "Page introuvable.")
            return Response(pdf[page - 1].get_pixmap(dpi=110).tobytes("png"), media_type="image/png")

    @app.get("/v1/equipment/{equipment_id}/history")
    def history(equipment_id: str, user: User):
        return mcp(user, "get_equipment_history", equipment_id)

    @app.get("/v1/equipment/{equipment_id}/tickets")
    def tickets(equipment_id: str, user: User):
        return mcp(user, "get_open_tickets", equipment_id)

    @app.post("/v1/drafts", status_code=201)
    def prepare(body: DraftRequest, user: User):
        equipment_access(user, body.equipment_id, write=True)
        expires, evidence = last_answers.get(user, (0, ""))
        if not body.attach_last_answer or expires < time.time():
            evidence = ""
        workflow = MaintenanceWorkflow(MaintenanceClient(maintenance, user))
        try:
            state = workflow.start(body.equipment_id, body.description, body.title.strip(), evidence)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from None
        # Un seul brouillon par utilisateur : le nouveau remplace l'ancien.
        draft = Draft(secrets.token_hex(8), workflow, time.time() + DRAFT_TTL, Lock())
        drafts[user] = draft
        return {"draft_id": draft.identifier, "status": state["status"], "draft": state["draft"],
                "content_hash": fingerprint(state["draft"]), "open_tickets": len(state["open_tickets"])}

    def decide(user, identifier, approve, content_hash=None):
        draft = owned_draft(user, identifier)
        with draft.lock:
            try:
                state = draft.workflow.snapshot()
                return draft.workflow.decide(approve, content_hash or fingerprint(state["draft"]))
            except ValueError as exc:
                raise HTTPException(409, str(exc)) from None
            except (PermissionError, RuntimeError) as exc:
                raise HTTPException(403, str(exc)) from None

    @app.post("/v1/drafts/{identifier}/approve")
    def approve(identifier: str, body: Approval, user: User):
        state = decide(user, identifier, True, body.content_hash)
        return {"status": state["status"], "ticket": state.get("ticket")}

    @app.post("/v1/drafts/{identifier}/cancel")
    def cancel(identifier: str, user: User):
        state = decide(user, identifier, False)
        return {"status": state["status"], "ticket": state.get("ticket")}

    return app
