"""Hybrid search (Supabase RRF) -> cross-encoder rerank -> top chunks."""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache

from ingest.config import SITE_NAMES
from .models import embed_query, rerank, use_cf

CANDIDATES = 20   # from hybrid_search
TOP_K = 6         # passed to the LLM
MAX_PER_URL = 3   # keep sources diverse
MIN_SCORE = 0.02  # reranker sigmoid score; below this a chunk is treated as irrelevant
MIN_SCORE_CF = 0.005  # Cloudflare bge-reranker-base: off-topic queries max ~0.003, weakest real query ~0.006

STOPWORDS = set("""
a an and are as at be but by can could do does for from have how i if in into is it its me my
of on or our should so than that the their them then there these they this to was we what when
where which who why will with would you your am been being did get got has had any about also
och att det som en ett är jag du vi de den för på med av till om hur kan ska vad var när inte
har min mitt mina eller från
""".split())


@dataclass
class Hit:
    url: str
    title: str
    site: str
    breadcrumb: str
    text: str
    last_updated: str | None
    fetched_at: str | None
    score: float


@lru_cache(maxsize=1)
def _sb():
    from ingest.db import DB
    return DB().sb


def keyword_query(q: str) -> str:
    """Natural-language question -> 'w1 or w2 ...' for websearch_to_tsquery (which ANDs by default)."""
    words = [w for w in re.findall(r"[\wåäöéü-]+", q.lower()) if len(w) > 2 and w not in STOPWORDS]
    return " or ".join(dict.fromkeys(words)) or q


def search(query: str, k: int = TOP_K) -> list[Hit]:
    vec = embed_query(query)
    rows = _sb().rpc("hybrid_search", {
        "query_text": keyword_query(query), "query_embedding": vec, "match_count": CANDIDATES,
    }).execute().data or []
    if not rows:
        return []
    scores = rerank(query, [r["text"] for r in rows])
    min_score = MIN_SCORE_CF if use_cf() else MIN_SCORE
    hits, per_url = [], Counter()
    for score, r in sorted(zip(scores, rows), key=lambda x: -x[0]):
        if score < min_score or per_url[r["url"]] >= MAX_PER_URL:
            continue
        per_url[r["url"]] += 1
        hits.append(Hit(url=r["url"], title=r.get("title") or r["url"],
                        site=SITE_NAMES.get(r.get("domain"), r.get("domain") or ""),
                        breadcrumb=r.get("breadcrumb") or "", text=r["text"],
                        last_updated=r.get("last_updated"), fetched_at=r.get("fetched_at"),
                        score=float(score)))
        if len(hits) == k:
            break
    return hits
