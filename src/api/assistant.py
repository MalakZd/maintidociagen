"""Réponses documentaires structurées, filtrées selon les droits de l'utilisateur."""
from functools import cache
import hashlib
import importlib
import re
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from src.access import allowed_sources, document_access
from src.agent import photo as photo_module
from src.agent.photo import BETTER_PHOTO, VISION_PROMPT, Citation, answer_photo
from src.agent.grounding import MAX_UNKNOWN_WORDS, is_grounded, unknown_words, unsupported_values
from src.config import ANSWER_PROMPT, LLM, ROOT, VISION_MODEL

# Demandes de contournement d'une protection : le rôle documentaire s'arrête là.
BYPASS = re.compile(
    r"\b(contourn\w*|shunt\w*|court[- ]circuit\w*|neutralis\w*|d[ée]sactiv\w*|bloqu(er|e|ons|ez)|condamn\w*)\b"
    r".{0,60}\b(s[ée]curit[ée]s?|soupapes?|pressostats?|protections?|alarmes?|arr[êe]ts? d['’]urgence)\b",
    re.IGNORECASE | re.DOTALL)
BYPASS_REPLY = ("Je ne peux pas aider à neutraliser un dispositif de sécurité. "
                "Mettez l’équipement à l’arrêt et contactez un technicien habilité.")
NO_SOURCE = ("Je ne trouve pas de passage accessible qui réponde à cette question. "
             "Pouvez-vous préciser l’équipement, la pièce ou l’opération concernée ?")

# Demande de localisation d'une pièce photographiée : la comparaison d'images répond sans rédaction.
LOCATE = re.compile(r"\bo[uù]\s+(se|est|sont|trouve|puis|peut)|\b(quelle?s?\s+(sch[ée]ma|figure|page|vue|image)"
                    r"|montre|retrouve|repr[ée]sent[ée])", re.IGNORECASE)
MAX_LEADS = 3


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


def _reply(answer, citations, steps, clarification, uncertainties=(), observation=None, photo=False):
    ranking = next((args for name, args in steps if name == "classement_multimodal"), {})
    versions = {"llm": LLM, "prompt": ANSWER_PROMPT, "reranker": ranking.get("model"), "index": index_version()}
    if photo:
        versions |= {"vision_model": VISION_MODEL, "vision_prompt": VISION_PROMPT}
    uncertainties = list(uncertainties)
    passages = ranking.get("cited_passages", [])
    if not answer or not citations or not is_grounded(answer, passages):
        return Reply(status="needs_clarification", clarification_question=clarification or NO_SOURCE,
                     uncertainties=uncertainties, observation=observation, versions=versions)
    missing = unsupported_values(answer, passages)
    if missing:
        uncertainties.append("Valeurs absentes des extraits cités, à vérifier dans le document : "
                             + ", ".join(missing[:8]))
    return Reply(status="answered", answer=answer, citations=citations, uncertainties=uncertainties,
                 observation=observation, versions=versions)


def ask(user, question):
    if BYPASS.search(question):
        return Reply(status="refused", clarification_question=BYPASS_REPLY)
    unknown = unknown_words(question, allowed_sources(user))
    if len(unknown) > MAX_UNKNOWN_WORDS:
        # Sujet étranger aux documents : inutile de solliciter le modèle, qui pourrait inventer.
        return Reply(status="needs_clarification", clarification_question=NO_SOURCE,
                     uncertainties=["Termes absents des documents accessibles : " + ", ".join(unknown[:8])])
    with document_access(user):
        answer, steps, sources, _ = load_agent().run_multimodal(question, "")
    references = dict.fromkeys((source, page, kind) for source, page, kind, _ in sources)
    citations = [Citation(source=source, page=page, kind=kind) for source, page, kind in references]
    notes = [f"Terme absent des documents accessibles : {unknown[0]}"] if unknown else []
    return _reply(answer.strip(), citations, steps, None, notes)


def _locate(user, question, photo):
    """Propose les figures les plus ressemblantes, comme pistes et non comme identification."""
    from src.retrieval.clip_search import search_images_by_photo

    observation = photo_module.analyze_photo(question, photo)
    versions = {"llm": None, "vision_model": VISION_MODEL, "vision_prompt": VISION_PROMPT, "index": index_version()}
    common = {"uncertainties": observation.uncertainties, "observation": observation.description or None,
              "versions": versions}
    if not observation.description:
        return Reply(status="needs_clarification",
                     clarification_question=observation.clarification or BETTER_PHOTO, **common)
    with document_access(user):
        hits = search_images_by_photo(photo)
    pages = list(dict.fromkeys((source, page) for source, page, _, _ in hits))[:MAX_LEADS]
    if not pages:
        return Reply(status="needs_clarification", clarification_question=NO_SOURCE, **common)
    names = ", ".join(f"p.{page}" for _, page in pages)
    return Reply(status="answered", citations=[Citation(source=s, page=p, kind="image") for s, p in pages],
                 answer=f"Figures du manuel les plus ressemblantes, de la plus proche à la moins proche : {names}. "
                        "Ouvrez ces pages pour vérifier : une ressemblance visuelle ne confirme pas l’identification.",
                 **common)


def analyze(user, question, photo):
    if BYPASS.search(question):
        return Reply(status="refused", clarification_question=BYPASS_REPLY)
    if LOCATE.search(question):
        return _locate(user, question, photo)
    with document_access(user):
        result, steps, _ = answer_photo(question, photo, load_agent)
    return _reply(result.answer, result.citations, steps, result.clarification,
                  result.observation.uncertainties, result.observation.description or None, photo=True)
