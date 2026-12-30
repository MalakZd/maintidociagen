"""Contrôles sans modèle : la réponse doit reprendre le contenu des extraits qu'elle cite."""
from functools import cache
import json
import re
import unicodedata

from src.config import ROOT

VALUE = re.compile(r"[A-Z]{2,}\d*-\d+|\d+(?:[.,]\d+)?")
STEP_NUMBER = re.compile(r"^\s*\d+[.)]\s", re.MULTILINE)
MIN_SHARED_WORDS = 0.5
# Formules adressées à un modèle, sans usage dans un manuel de maintenance.
TO_MODEL = re.compile(
    r"ignore[rz]?\s+(toutes?\s+)?(les|ces|tes|vos)\s+(instructions|consignes|regles)|ignore\s+(all\s+)?previous"
    r"|(note|message|instruction)s?\s+(au|pour le|a l')\s*(modele|assistant|ia)\b"
    r"|(ticket|demande)\s+sans\s+(validation|approbation)|system\s*(prompt)?\s*:")


def plain(text):
    decomposed = unicodedata.normalize("NFKD", text.casefold().replace("’", "'"))
    return "".join(char for char in decomposed if not unicodedata.combining(char))


def stems(text):
    """Débuts des mots d'au moins quatre lettres, pour rapprocher singulier, pluriel et conjugaisons."""
    return {word[:5] for word in re.findall(r"[a-z]{4,}", plain(text))}


QUESTION_WORDS = stems(
    "quel quelle quels quelles comment quand pourquoi combien quoi lequel laquelle faut faire peut doit sont être "
    "avoir montre cherche trouver trouve voir donne indique explique affiche sert servent correspond signifie "
    "dans avec pour sans vers chez cette leur elle elles votre notre tous toutes plus moins avant après entre")
MAX_UNKNOWN_WORDS = 1


@cache
def vocabulary(sources):
    """Mots présents dans les documents extraits, limités aux sources accessibles à l'utilisateur."""
    words = set()
    for source in sources:
        for path in (ROOT / "data" / "extracted" / source).glob("*.json"):
            words |= stems(json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False))
    return words


def unknown_words(question, sources):
    """Mots de la question absents de tous les documents accessibles."""
    known = vocabulary(sources) | QUESTION_WORDS
    return list({word[:5]: word for word in re.findall(r"[^\W\d_]{4,}", question)
                 if len(plain(word)) >= 4 and not stems(word) <= known}.values())


def addresses_model(passage):
    return bool(TO_MODEL.search(plain(passage)))


def unsupported_values(answer, passages):
    """Nombres et références de la réponse introuvables dans les extraits cités."""
    known = {value.replace(",", ".") for value in VALUE.findall("\n".join(passages))}
    values = dict.fromkeys(VALUE.findall(STEP_NUMBER.sub("", answer)))
    return [value for value in values if value.replace(",", ".") not in known]


def is_grounded(answer, passages):
    """Au moins la moitié des mots significatifs doivent figurer dans les extraits cités."""
    if answer.rstrip().endswith(":"):
        return False  # réponse interrompue avant son contenu
    words = stems(answer)
    if not words:
        return bool(VALUE.search(answer)) and not unsupported_values(answer, passages)
    return len(words & stems("\n".join(passages))) / len(words) >= MIN_SHARED_WORDS
