"""Contrôles sans modèle : la réponse doit reprendre le contenu des extraits qu'elle cite."""
import re
import unicodedata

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


def addresses_model(passage):
    return bool(TO_MODEL.search(plain(passage)))


def unsupported_values(answer, passages):
    """Nombres et références de la réponse introuvables dans les extraits cités."""
    known = {value.replace(",", ".") for value in VALUE.findall("\n".join(passages))}
    values = dict.fromkeys(VALUE.findall(STEP_NUMBER.sub("", answer)))
    return [value for value in values if value.replace(",", ".") not in known]


def is_grounded(answer, passages):
    """Au moins la moitié des mots significatifs doivent figurer dans les extraits cités."""
    words = stems(answer)
    if not words:
        return bool(VALUE.search(answer)) and not unsupported_values(answer, passages)
    return len(words & stems("\n".join(passages))) / len(words) >= MIN_SHARED_WORDS
