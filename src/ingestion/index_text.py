import json, sys
from pathlib import Path

import psycopg2

from llama_index.core import VectorStoreIndex, StorageContext, Settings, Document
from llama_index.core.node_parser import SentenceSplitter
from llama_index.core.schema import TextNode
from llama_index.embeddings.huggingface import HuggingFaceEmbedding
from llama_index.vector_stores.postgres import PGVectorStore

DB_PARAMS = {
    "database": "maintidoc",
    "host": "127.0.0.1",
    "port": 5433,
    "user": "maintidoc",
    "password": "change_me",
}

def build_nodes(records_path: str):
    records = json.loads(Path(records_path).read_text(encoding="utf-8"))
    splitter = SentenceSplitter(chunk_size=512, chunk_overlap=64)
    nodes = []
    for r in records:
        meta = {"source": r["source"], "page": r["page"], "type": r["type"]}
        if r["type"] == "text":
            doc = Document(text=r["content"], metadata=meta)

            nodes.extend(splitter.get_nodes_from_documents([doc]))
        elif r["type"] == "table":
            # un tableau = un seul chunk, on ne le coupe pas
            nodes.append(TextNode(text=r["content"], metadata=meta))
    return nodes

if __name__ == "__main__":
    try:
        psycopg2.connect(**DB_PARAMS, connect_timeout=5).close()
    except psycopg2.Error as exc:
        sys.exit(f"Connexion PostgreSQL impossible : {exc}")
    print("Connexion PostgreSQL OK", flush=True)

    Settings.embed_model = HuggingFaceEmbedding(model_name="BAAI/bge-m3")
    Settings.llm = None
    vector_store = PGVectorStore.from_params(
        **DB_PARAMS, table_name="maintidoc_text", embed_dim=1024
    )
    nodes = build_nodes(sys.argv[1])
    print(f"{len(nodes)} chunks à indexer")
    storage = StorageContext.from_defaults(vector_store=vector_store)
    VectorStoreIndex(nodes, storage_context=storage, show_progress=True)
    print("Indexation terminée")