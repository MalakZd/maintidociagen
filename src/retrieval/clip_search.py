from functools import cache
from io import BytesIO

from PIL import Image, ImageOps
import psycopg2

from src.access import ALLOWED_SOURCES
from src.config import DB
from sentence_transformers import SentenceTransformer

_text_model = None

def _nearest(vector, k):
    """Figures les plus proches, limitées aux documents accessibles à l'utilisateur."""
    sources = ALLOWED_SOURCES.get()
    if sources is not None and not sources:
        return []
    lit = "[" + ",".join(f"{x:.6f}" for x in vector) + "]"
    conn = psycopg2.connect(**DB)
    try:
        with conn, conn.cursor() as cur:
            cur.execute("""SELECT source, page, image_path,
                                  1 - (embedding <=> %s::vector) AS score
                           FROM maintidoc_clip
                           WHERE %s::text[] IS NULL OR source = ANY(%s::text[])
                           ORDER BY embedding <=> %s::vector LIMIT %s""",
                        (lit, *[list(sources) if sources is not None else None] * 2, lit, k))
            return cur.fetchall()
    finally:
        conn.close()


def search_images_clip(query: str, k: int = 3):
    global _text_model
    if _text_model is None:
        _text_model = SentenceTransformer(
            "sentence-transformers/clip-ViT-B-32-multilingual-v1")
    return _nearest(_text_model.encode(query, normalize_embeddings=True), k)


@cache
def _image_model():
    return SentenceTransformer("sentence-transformers/clip-ViT-B-32")


def search_images_by_photo(content: bytes, k: int = 5):
    """Compare directement une photo aux figures du manuel."""
    with Image.open(BytesIO(content), formats=["JPEG", "PNG"]) as original:
        image = ImageOps.exif_transpose(original).convert("RGB")
        image.thumbnail((448, 448))
    return _nearest(_image_model().encode(image, normalize_embeddings=True), k)

if __name__ == "__main__":
    import sys
    q = " ".join(sys.argv[1:]) or "panneau de commande électronique"
    for source, page, path, score in search_images_clip(q):
        print(f"p.{page} score={score:.2f}  {path}")