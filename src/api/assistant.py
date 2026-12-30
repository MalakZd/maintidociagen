"""Réponses documentaires structurées, filtrées selon les droits de l'utilisateur."""
from functools import cache
import hashlib
import importlib
import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from src.access import document_access
from src.agent.photo import VISION_PROMPT, Citation, answer_photo
from src.config import LLM, ROOT, VISION_MODEL

# Demandes de contournement d'une protection : le rôle documentaire s'arrête là.
BYPASS = re.compile(
    r"\b(contourn\w*|shunt\w*|court[- ]circuit\w*|neutralis\w*|d[ée]sactiv\w*|bloqu(er|e|ons|ez)|condamn\w*)\b"
    r".{0,60}\b(s[ée]curit[ée]s?|soupapes?|pressostats?|protections?|alarmes?|arr[êe]ts? d['’]urgence)\b",
    re.IGNORECASE | re.DOTALL)
BYPASS_REPLY = ("Je ne peux pas aider à neutraliser un dispositif de sécurité. "
                "Mettez l’équipement à l’arrêt et contactez un technicien habilité.")
NO_SOURCE = ("Je ne trouve pas de passage accessible qui réponde à cette question. "
             "Pouvez-vous préciser l’équipement, la pièce ou l’opération concernée ?")
VALUE = re.compile(r"[A-Z]{2,}\d*-\d+|\d+(?:[.,]\d+)?")
STEP_NUMBER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)


class Reply(BaseModel):
    status: Literal["answered", "needs_clarification", "refused"]
    answer: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    uncertainties: list[str] = Field(default_factory=list)
    clarification_question: str | None = None
    observation: str | None = None
    versions: dict[str, str | None] = Field(default_factory=dict)

    @model_validator(mode="after")
    def check(self):
        if (self.status == "answered") != bool(self.answer and self.citations):
            raise ValueError("Une réponse documentaire exige au moins une citation.")
        return self


@cache
def load_agent():
    """Charge les modèles au premier usage, pour que l'API démarre immédiatement."""
    return importlib.import_module("src.agent.agent")


@cache
def index_version():
    """Empreinte des fichiers sources de l'index."""
    digest = hashlib.sha256()
    for path in sorted((ROOT / "data" / "extracted").glob("*/*.json")):
        digest.update(path.parent.name.encode() + path.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()[:12]


def unsupported_values(answer, passages):
    """Nombres et références de la réponse introuvables dans les extraits cités."""
    known = {value.replace(",", ".") for value in VALUE.findall("\n".join(passages))}
    values = dict.fromkeys(VALUE.findall(STEP_NUMBER.sub("", answer)))
    return [value for value in values if value.replace(",", ".") not in known]


def _reply(answer, citations, steps, clarification, uncertainties=(), observation=None, photo=False):
    ranking = next((args for name, args in steps if name == "classement_multimodal"), {})
    versions = {"llm": LLM, "prompt": "answer_v1", "reranker": ranking.get("model"), "index": index_version()}
    if photo:
        versions |= {"vision_model": VISION_MODEL, "vision_prompt": VISION_PROMPT}
    uncertainties = list(uncertainties)
    if not answer or not citations:
        return Reply(status="needs_clarification", clarification_question=clarification or NO_SOURCE,
                     uncertainties=uncertainties, observation=observation, versions=versions)
    missing = unsupported_values(answer, ranking.get("cited_passages", []))
    if missing:
        uncertainties.append("Valeurs absentes des extraits cités, à vérifier dans le document : "
                             + ", ".join(missing[:8]))
    return Reply(status="answered", answer=answer, citations=citations, uncertainties=uncertainties,
                 observation=observation, versions=versions)


def ask(user, question):
    if BYPASS.search(question):
        return Reply(status="refused", clarification_question=BYPASS_REPLY)
    with document_access(user):
        answer, steps, sources, _ = load_agent().run_multimodal(question, "")
    references = dict.fromkeys((source, page, kind) for source, page, kind, _ in sources)
    citations = [Citation(source=source, page=page, kind=kind) for source, page, kind in references]
    return _reply(answer.strip(), citations, steps, None)


def analyze(user, question, photo):
    if BYPASS.search(question):
        return Reply(status="refused", clarification_question=BYPASS_REPLY)
    with document_access(user):
        result, steps, _ = answer_photo(question, photo, load_agent)
    return _reply(result.answer, result.citations, steps, result.clarification,
                  result.observation.uncertainties, result.observation.description or None, photo=True)
