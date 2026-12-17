"""Fusion et reclassement de résultats issus des index du manuel."""
from dataclasses import dataclass, replace
from functools import cache
import json
import logging
from math import isfinite
from pathlib import Path
from threading import Lock


ROOT = Path(__file__).resolve().parents[2]
RERANKER_NAME = "mmarco-mMiniLMv2-L12-H384-v1"
RERANKER_PATH = ROOT / ".runtime" / "models" / RERANKER_NAME
RERANKER_LOCK = Lock()
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Candidate:
    source: str
    page: int
    kind: str
    identifier: str
    passage: str
    image_path: str | None = None
    clip_score: float | None = None

    @property
    def key(self):
        return self.source, self.page, self.kind, self.identifier


def _filename(path: str) -> str:
    return path.replace("\\", "/").rsplit("/", 1)[-1]


def indexed_candidate(node) -> Candidate:
    metadata = node.metadata
    path = metadata.get("image_path")
    return Candidate(
        source=metadata["source"], page=int(metadata["page"]), kind=metadata["type"],
        identifier=_filename(path) if path else node.node_id,
        passage=node.text.strip()[:1200], image_path=path,
    )


def _image_descriptions(source: str) -> dict[str, str]:
    if source != _filename(source) or source in {".", ".."}:
        return {}
    path = ROOT / "data" / "extracted" / source / "image_descriptions.json"
    if not path.is_file():
        return {}
    descriptions = json.loads(path.read_text(encoding="utf-8"))
    return {_filename(name): record["description"] or "" for name, record in descriptions.items()}


def visual_candidates(hits) -> list[Candidate]:
    descriptions = {source: _image_descriptions(source) for source in {hit[0] for hit in hits}}
    return [
        Candidate(source, int(page), "image", _filename(path), descriptions[source].get(_filename(path), ""),
                  image_path=path, clip_score=float(score))
        for source, page, path, score in hits
    ]


def fuse_rankings(rankings) -> list[Candidate]:
    """Applique Reciprocal Rank Fusion aux listes ordonnées des index."""
    candidates = {}
    scores = {}
    for ranking in rankings:
        seen = set()
        for rank, candidate in enumerate(ranking, start=1):
            key = candidate.key
            if key in seen:
                continue
            seen.add(key)
            previous = candidates.get(key)
            candidates[key] = candidate if previous is None else replace(
                previous, passage=previous.passage or candidate.passage,
                clip_score=previous.clip_score if previous.clip_score is not None else candidate.clip_score,
            )
            scores[key] = scores.get(key, 0.0) + 1 / (60 + rank)
    return [candidates[key] for key in sorted(scores, key=scores.get, reverse=True)]


@cache
def _load_reranker():
    if not (RERANKER_PATH / "model.safetensors").is_file():
        raise FileNotFoundError(RERANKER_PATH)
    from sentence_transformers import CrossEncoder

    return CrossEncoder(str(RERANKER_PATH), local_files_only=True, max_length=256,
                        model_kwargs={"use_safetensors": True})


def rerank(query: str, fused: list[Candidate]) -> tuple[list[Candidate], str | None]:
    if not fused:
        return fused, None
    try:
        with RERANKER_LOCK:
            model = _load_reranker()
        pairs = [(query, candidate.passage or "Figure extraite du manuel.") for candidate in fused]
        scores = [float(score) for score in model.predict(pairs, batch_size=4, show_progress_bar=False)]
        if len(scores) != len(fused) or not all(map(isfinite, scores)):
            raise ValueError("Scores de reclassement invalides.")
    except FileNotFoundError:
        return fused, None
    except (ImportError, OSError, RuntimeError, ValueError):
        LOGGER.exception("Reclassement local indisponible")
        return fused, None
    ranked = sorted(zip(scores, fused), key=lambda item: item[0], reverse=True)
    return [candidate for _, candidate in ranked], RERANKER_NAME
