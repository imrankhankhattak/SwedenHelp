"""Query-time models: Cloudflare Workers AI when CF creds are set (hosted app), else local models."""
from __future__ import annotations

import math
import os
from functools import lru_cache

import httpx

CF_EMBED = "@cf/baai/bge-m3"
CF_RERANK = "@cf/baai/bge-reranker-base"
LOCAL_RERANK = "BAAI/bge-reranker-v2-m3"


def _cf() -> tuple[str, str] | None:
    account = os.environ.get("CF_ACCOUNT_ID", "").strip()
    token = os.environ.get("CF_API_TOKEN", "").strip()
    return (account, token) if account and token else None


def _cf_run(model: str, payload: dict) -> dict:
    account, token = _cf()
    r = httpx.post(f"https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}",
                   headers={"Authorization": f"Bearer {token}"}, json=payload, timeout=20)
    r.raise_for_status()
    return r.json()["result"]


def use_cf() -> bool:
    return _cf() is not None


def _normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def embed_query(text: str) -> list[float]:
    if not use_cf():
        from ingest.embed import embed  # local model (needs torch)

        return embed([text], batch_size=1)[0]
    return _normalize(_cf_run(CF_EMBED, {"text": [text]})["data"][0])


@lru_cache(maxsize=1)
def _local_reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(LOCAL_RERANK, device="cpu", max_length=512)


def rerank(query: str, texts: list[str]) -> list[float]:
    """Relevance score in [0, 1] per text, same order as texts."""
    if not use_cf():
        return [float(s) for s in _local_reranker().predict([(query, t) for t in texts], batch_size=8)]
    resp = _cf_run(CF_RERANK, {"query": query, "contexts": [{"text": t} for t in texts]})["response"]
    scores = [0.0] * len(texts)
    for item in resp:
        scores[item["id"]] = float(item["score"])
    return scores
