"""Question documentaire à partir d'une photo analysée localement."""
from io import BytesIO
from typing import Literal

from ollama import Client
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator


MAX_PHOTO_MB = 10
MAX_PHOTO_PIXELS = 40_000_000
VISION_MODEL = "qwen3.5:latest"
BETTER_PHOTO = "Peux-tu envoyer une photo nette de l’équipement, prise de face et bien éclairée ?"


class InvalidPhoto(ValueError):
    """La photo envoyée ne peut pas être lue ou dépasse les limites acceptées."""


class PhotoObservation(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    description: str = Field(max_length=400)
    uncertainties: list[str] = Field(max_length=3)
    clarification: str | None = Field(max_length=240)


class Citation(BaseModel):
    source: str = Field(min_length=1)
    page: int = Field(ge=1)
    kind: Literal["text", "table", "image"]


class PhotoAnswer(BaseModel):
    observation: PhotoObservation
    answer: str | None = None
    citations: list[Citation] = Field(default_factory=list)
    clarification: str | None = None

    @model_validator(mode="after")
    def validate_outcome(self):
        if self.answer and self.citations and not self.clarification:
            return self
        if self.clarification and not self.answer and not self.citations:
            return self
        raise ValueError("Une réponse photo doit fournir des sources ou demander une clarification.")


def analyze_photo(question: str, content: bytes) -> PhotoObservation:
    if len(content) > MAX_PHOTO_MB * 1024 * 1024:
        raise InvalidPhoto(f"Choisis une photo de {MAX_PHOTO_MB} Mo maximum.")

    try:
        with Image.open(BytesIO(content), formats=["JPEG", "PNG"]) as original:
            if original.width * original.height > MAX_PHOTO_PIXELS:
                raise InvalidPhoto("La photo est trop grande. Choisis une version de 40 mégapixels maximum.")
            image = ImageOps.exif_transpose(original).convert("RGB")
            image.thumbnail((448, 448))
    except (OSError, Image.DecompressionBombError) as exc:
        raise InvalidPhoto("Impossible de lire la photo. Choisis un fichier JPG ou PNG valide.") from exc

    darkest, lightest = image.convert("L").getextrema()
    if min(image.size) < 32 or lightest - darkest < 12:
        return PhotoObservation(description="", uncertainties=["Les détails de la photo sont illisibles."],
                                clarification=BETTER_PHOTO)

    jpeg = BytesIO()
    image.save(jpeg, format="JPEG", quality=90)
    reply = Client(host="http://127.0.0.1:11434", timeout=420).chat(
        model=VISION_MODEL,
        messages=[
            {"role": "system", "content": (
                "Analyse la photo d’équipement pour guider une recherche documentaire. "
                "Écris en français, au maximum 45 mots au total. Décris les pièces reconnaissables. "
                "Laisse description vide si aucune pièce n’est identifiable. "
                "Liste les détails importants qui sont illisibles. Si la pièce visée est reconnaissable, "
                "clarification vaut null, même si sa référence est illisible. Sinon demande dans "
                "clarification une vue précise ou la référence de l’équipement. "
                "Évite tout diagnostic, consigne technique ou référence de manuel."
            )},
            {"role": "user", "content": question, "images": [jpeg.getvalue()]},
        ],
        format=PhotoObservation.model_json_schema(),
        think=False,
        options={"temperature": 0, "num_ctx": 2048, "num_predict": 320},
        keep_alive=0,
    )
    try:
        return PhotoObservation.model_validate_json(reply.message.content or "")
    except ValidationError:
        return PhotoObservation(description="", uncertainties=["L’observation visuelle est incomplète."],
                                clarification=BETTER_PHOTO)


def answer_photo(question: str, content: bytes, load_agent):
    observation = analyze_photo(question, content)
    if not observation.description:
        return PhotoAnswer(observation=observation, clarification=observation.clarification or BETTER_PHOTO), [], []

    document_sources = []
    images = []
    answer, steps, _ = load_agent().run_agent(
        question, verbose=False, image_results=images, document_sources=document_sources,
        visual_context=observation.description,
    )
    unique_references = dict.fromkeys(
        (source, page, kind) for source, page, kind, _ in document_sources if source
    )
    citations = [Citation(source=source, page=page, kind=kind) for source, page, kind in unique_references]
    if not citations or not answer.strip() or answer.strip().casefold().startswith("je ne trouve pas cette information"):
        return PhotoAnswer(
            observation=observation,
            clarification=observation.clarification or (
                "Peux-tu préciser la référence de l’équipement ou la pièce que tu veux retrouver dans le manuel ?"
            ),
        ), steps, []
    return PhotoAnswer(observation=observation, answer=answer, citations=citations), steps, images
