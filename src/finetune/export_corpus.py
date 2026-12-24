"""Exporte les passages indexés (textes, tableaux, descriptions d'images) pour l'adaptation du reranker.

Les textes vont dans data/reranker/corpus.jsonl (versionné) ; les embeddings BGE-M3 déjà calculés
vont dans .runtime/reranker/corpus_embeddings.npy (non versionné, recalculable).
"""
import json
from pathlib import Path

import numpy as np
import psycopg2

ROOT = Path(__file__).resolve().parents[2]
CORPUS = ROOT / "data" / "reranker" / "corpus.jsonl"
EMBEDDINGS = ROOT / ".runtime" / "reranker" / "corpus_embeddings.npy"
DB = dict(host="127.0.0.1", port=5433, user="maintidoc", password="change_me", dbname="maintidoc")


def main():
    with psycopg2.connect(**DB) as connection, connection.cursor() as cursor:
        cursor.execute(
            "SELECT node_id, metadata_->>'source', (metadata_->>'page')::int, metadata_->>'type', "
            "metadata_->>'image_path', text, embedding::text FROM data_maintidoc_text "
            "ORDER BY metadata_->>'source', (metadata_->>'page')::int, id"
        )
        rows = cursor.fetchall()
    CORPUS.parent.mkdir(parents=True, exist_ok=True)
    EMBEDDINGS.parent.mkdir(parents=True, exist_ok=True)
    vectors = []
    with CORPUS.open("w", encoding="utf-8") as out:
        for node_id, source, page, kind, image_path, text, embedding in rows:
            record = {"id": node_id, "source": source, "page": page, "type": kind, "text": text.strip()}
            if image_path:
                record["image"] = image_path.replace("\\", "/").rsplit("/", 1)[-1]
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            vectors.append(json.loads(embedding))
    np.save(EMBEDDINGS, np.asarray(vectors, dtype=np.float32))
    print(f"{len(rows)} passages exportés vers {CORPUS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
