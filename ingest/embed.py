"""BAAI/bge-m3 dense embeddings (1024-d, L2-normalised). Same model for docs and queries."""
from __future__ import annotations

from functools import lru_cache

MODEL_NAME = "BAAI/bge-m3"


@lru_cache(maxsize=1)
def _model():
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(MODEL_NAME, device="cpu")
    model.max_seq_length = 1024  # chunks are ~500 tokens; caps memory on CPU
    return model


def embed(texts: list[str], batch_size: int = 8) -> list[list[float]]:
    if not texts:
        return []
    vecs = _model().encode(texts, batch_size=batch_size, normalize_embeddings=True,
                           show_progress_bar=len(texts) > 32)
    return [v.tolist() for v in vecs]
