"""Droits documentaires. Le filtrage a lieu dans les index, avant toute transmission au modèle."""
from contextlib import contextmanager
from contextvars import ContextVar
import json

from src.config import ROOT, RUNTIME

REGISTRY = ROOT / "config" / "documents.json"
LOCAL_REGISTRY = RUNTIME / "access" / "documents.json"  # documents importés depuis l'interface

USER_GROUPS = {
    "technicien-demo": {"maintenance", "formation"},
    "lecteur-demo": {"maintenance"},
    "autre-technicien": {"formation"},
}

# None : outil d'administration locale, sans filtre. L'API et l'interface fixent toujours une liste.
ALLOWED_SOURCES = ContextVar("allowed_sources", default=None)


def documents() -> dict:
    registry = json.loads(REGISTRY.read_text(encoding="utf-8"))
    if LOCAL_REGISTRY.is_file():
        # Un import local ne peut pas élargir les droits d'un document versionné.
        registry = {**json.loads(LOCAL_REGISTRY.read_text(encoding="utf-8")), **registry}
    return registry


def allowed_sources(user: str) -> tuple[str, ...]:
    """Un document absent du registre n'est visible par personne."""
    groups = USER_GROUPS.get(user, set())
    return tuple(sorted(name for name, entry in documents().items() if groups & set(entry["groups"])))


def register_upload(source: str, user: str):
    entries = json.loads(LOCAL_REGISTRY.read_text(encoding="utf-8")) if LOCAL_REGISTRY.is_file() else {}
    entries[source] = {"title": source, "version": "1", "equipment_ids": [],
                       "groups": sorted(USER_GROUPS.get(user, set()))}
    LOCAL_REGISTRY.parent.mkdir(parents=True, exist_ok=True)
    LOCAL_REGISTRY.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")


@contextmanager
def document_access(user: str):
    token = ALLOWED_SOURCES.set(allowed_sources(user))
    try:
        yield
    finally:
        ALLOWED_SOURCES.reset(token)
