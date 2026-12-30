"""Configuration commune : variables d'environnement, fichier .env local et prompts versionnés."""
from functools import cache
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUNTIME = Path(os.environ.get("MAINTIDOC_RUNTIME", ROOT / ".runtime"))


def load_env(path=ROOT / ".env"):
    """Lit .env sans écraser l'environnement. Les secrets restent hors de Git."""
    if not Path(path).is_file():
        return
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        name, separator, value = line.strip().partition("=")
        if separator and not name.startswith("#"):
            os.environ.setdefault(name.strip(), value.strip().strip("\"'"))


load_env()


def number(name, default):
    return int(os.environ.get(name) or default)


# Le mot de passe par défaut est celui de la base locale de développement, limitée à 127.0.0.1.
DB = {
    "database": os.environ.get("MAINTIDOC_DB_NAME", "maintidoc"),
    "host": os.environ.get("MAINTIDOC_DB_HOST", "127.0.0.1"),
    "port": number("MAINTIDOC_DB_PORT", 5433),
    "user": os.environ.get("MAINTIDOC_DB_USER", "maintidoc"),
    "password": os.environ.get("MAINTIDOC_DB_PASSWORD") or "change_me",
}
OLLAMA_URL = os.environ.get("MAINTIDOC_OLLAMA_URL", "http://127.0.0.1:11434")
LLM = os.environ.get("MAINTIDOC_LLM", "qwen3.5:latest")
VISION_MODEL = os.environ.get("MAINTIDOC_VISION_MODEL", "qwen3.5:latest")
# Sans GPU, un appel au modèle dure souvent plus d'une minute. Avec un GPU, viser 60 s.
LLM_TIMEOUT = number("MAINTIDOC_LLM_TIMEOUT", 420)
LLM_MAX_TOKENS = number("MAINTIDOC_LLM_MAX_TOKENS", 700)
ANSWER_PROMPT = os.environ.get("MAINTIDOC_ANSWER_PROMPT", "answer_v2")


@cache
def load_prompt(name: str) -> dict:
    """Charge prompts/<name>.yaml ; le nom contient la version, par exemple answer_v1."""
    import yaml

    prompt = yaml.safe_load((ROOT / "prompts" / f"{name}.yaml").read_text(encoding="utf-8"))
    if f"{prompt['id']}_v{prompt['version']}" != name:
        raise ValueError(f"Prompt {name} : identifiant ou version incohérent.")
    return prompt
