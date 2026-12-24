"""Outils partagés par la construction du jeu de données, l'entraînement et l'évaluation du reranker."""
import json
import math
import os
import re
import unicodedata
from functools import cache
from pathlib import Path

import numpy as np

os.environ.setdefault("HF_HUB_OFFLINE", "1")

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "reranker"
RUNTIME = ROOT / ".runtime" / "reranker"
MODELS = ROOT / ".runtime" / "models"
BASE_RERANKER = MODELS / "mmarco-mMiniLMv2-L12-H384-v1"
BASE_RERANKER_REVISION = "1427fd6"
ADAPTED_NAME = "maintidoc-reranker-v1"
ADAPTED_RERANKER = MODELS / ADAPTED_NAME

# Découpage par pages : aucune question de validation ou de test ne partage une page pertinente
# avec une question d'entraînement. Le document Orion entier est réservé au test (document inédit).
TEST_PAGES = {("pacific_compresseur_plongee", p) for p in (11, 12, 17, 20, 21, 27, 33, 34, 41, 44, 50, 58)}
VAL_PAGES = {("pacific_compresseur_plongee", p) for p in (7, 13, 25, 38, 47, 51)}
TEST_SOURCES = {"demo_upload_atelier_orion"}

# Paramètres de la recherche de l'application (src/agent/agent.py, src/retrieval/multimodal.py).
PIPELINE_K = {"text": 4, "table": 3, "image": 3}
MIN_INDEX_SCORE = 0.40
CLIP_K = 5
RRF_K = 60
DENSE_K = 20
PASSAGE_CHARS = 1200


def read_jsonl(path: Path) -> list[dict]:
    with path.open(encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def write_jsonl(path: Path, records) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for record in records:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")


def normalize(text: str) -> str:
    """Forme comparable d'un texte : sans balises Markdown, apostrophes et espaces unifiés."""
    text = unicodedata.normalize("NFC", text).replace("’", "'").replace("<br>", " ").lower()
    text = re.sub(r"[|*_~]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def split_of(pages: set[tuple[str, int]]) -> str | None:
    """Renvoie la partition d'une question, ou None si ses pages pertinentes chevauchent deux partitions."""
    def part(key):
        if key[0] in TEST_SOURCES or key in TEST_PAGES:
            return "test"
        return "val" if key in VAL_PAGES else "train"

    parts = {part(key) for key in pages}
    return parts.pop() if len(parts) == 1 else None


def page_split(record: dict) -> str:
    return split_of({(record["source"], record["page"])})


def passage_text(record: dict) -> str:
    """Texte présenté au reranker, identique à celui de l'application (passage tronqué)."""
    return record["text"].strip()[:PASSAGE_CHARS] or "Figure extraite du manuel."


@cache
def corpus():
    records = read_jsonl(DATA / "corpus.jsonl")
    embeddings = np.load(RUNTIME / "corpus_embeddings.npy")
    if len(records) != len(embeddings):
        raise ValueError("corpus.jsonl et corpus_embeddings.npy ne correspondent pas : relancer export_corpus.")
    return records, embeddings / np.linalg.norm(embeddings, axis=1, keepdims=True)


@cache
def _embedder():
    from llama_index.embeddings.huggingface import HuggingFaceEmbedding

    return HuggingFaceEmbedding(model_name="BAAI/bge-m3")


def query_embeddings(questions: list[str]) -> np.ndarray:
    """Encode les questions comme l'agent (BGE-M3 via LlamaIndex), avec un cache sur disque."""
    cache_path = RUNTIME / "query_embeddings.json"
    cached = json.loads(cache_path.read_text(encoding="utf-8")) if cache_path.is_file() else {}
    missing = [q for q in dict.fromkeys(questions) if q not in cached]
    if missing:
        model = _embedder()
        for question in missing:
            cached[question] = model.get_query_embedding(question)
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(json.dumps(cached), encoding="utf-8")
    vectors = np.asarray([cached[q] for q in questions], dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


def dense_candidates(query_vector: np.ndarray, k: int = DENSE_K) -> list[int]:
    """Les k passages les plus proches (cosinus BGE-M3), tous types confondus."""
    _, embeddings = corpus()
    scores = embeddings @ query_vector
    return [int(i) for i in np.argsort(-scores)[:k]]


@cache
def _clip_text_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer("sentence-transformers/clip-ViT-B-32-multilingual-v1")


def _clip_hits(question: str) -> list[tuple[str, str]]:
    import psycopg2

    vector = _clip_text_model().encode(question, normalize_embeddings=True)
    literal = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
    with psycopg2.connect(host="127.0.0.1", port=5433, user="maintidoc", password="change_me",
                          dbname="maintidoc") as connection, connection.cursor() as cursor:
        cursor.execute("SELECT source, image_path FROM maintidoc_clip ORDER BY embedding <=> %s::vector LIMIT %s",
                       (literal, CLIP_K))
        return [(source, path.replace("\\", "/").rsplit("/", 1)[-1]) for source, path in cursor.fetchall()]


def pipeline_candidates(question: str, query_vector: np.ndarray) -> list[int]:
    """Reproduit la liste fusionnée de l'application : index par type filtrés, CLIP, puis RRF."""
    records, embeddings = corpus()
    scores = embeddings @ query_vector
    rankings = []
    for kind, k in PIPELINE_K.items():
        ranked = [i for i in np.argsort(-scores) if records[i]["type"] == kind][:k]
        rankings.append([int(i) for i in ranked if scores[i] >= MIN_INDEX_SCORE])
    by_image = {(r["source"], r.get("image")): i for i, r in enumerate(records) if r["type"] == "image"}
    rankings.append([by_image[hit] for hit in _clip_hits(question) if hit in by_image])
    fused = {}
    for ranking in rankings:
        for rank, index in enumerate(dict.fromkeys(ranking), start=1):
            fused[index] = fused.get(index, 0.0) + 1 / (RRF_K + rank)
    return sorted(fused, key=fused.get, reverse=True)


def load_cross_encoder(path: Path):
    from sentence_transformers import CrossEncoder

    if not (path / "model.safetensors").is_file():
        raise FileNotFoundError(f"Poids du reranker absents : {path}")
    return CrossEncoder(str(path), local_files_only=True, max_length=256, model_kwargs={"use_safetensors": True})


def rerank(model, question: str, candidates: list[int]) -> list[int]:
    if not candidates:
        return []
    records, _ = corpus()
    pairs = [(question, passage_text(records[i])) for i in candidates]
    scores = model.predict(pairs, batch_size=16, show_progress_bar=False)
    order = sorted(range(len(candidates)), key=lambda j: float(scores[j]), reverse=True)
    return [candidates[j] for j in order]


def ndcg_at(ranking: list[int], relevant: set[int], k: int = 5) -> float:
    dcg = sum(1 / math.log2(rank + 1) for rank, i in enumerate(ranking[:k], start=1) if i in relevant)
    ideal = sum(1 / math.log2(rank + 1) for rank in range(1, min(len(relevant), k) + 1))
    return dcg / ideal if ideal else 0.0


def mrr_at(ranking: list[int], relevant: set[int], k: int = 10) -> float:
    return next((1 / rank for rank, i in enumerate(ranking[:k], start=1) if i in relevant), 0.0)


def recall_at(ranking: list[int], relevant: set[int], k: int = 5) -> float:
    return len(relevant & set(ranking[:k])) / len(relevant) if relevant else 0.0
