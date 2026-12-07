"""Query-time database access with two backends.

- DATABASE_URL set  -> plain Postgres via psycopg (local Docker / CI / any managed Postgres).
- otherwise         -> Supabase client (production on Render).

Both call the same SQL function, hybrid_search(), defined in db/schema.sql.
"""
from __future__ import annotations

import os
from functools import lru_cache


def backend() -> str:
    return "postgres" if os.environ.get("DATABASE_URL", "").strip() else "supabase"


@lru_cache(maxsize=1)
def _pg():
    import psycopg
    from psycopg.rows import dict_row
    return psycopg.connect(os.environ["DATABASE_URL"], autocommit=True, row_factory=dict_row)


@lru_cache(maxsize=1)
def _sb():
    from ingest.db import DB
    return DB().sb


def hybrid_search(query_text: str, query_embedding: list[float], match_count: int) -> list[dict]:
    if backend() == "postgres":
        vec = "[" + ",".join(f"{x:.7f}" for x in query_embedding) + "]"
        with _pg().cursor() as cur:
            cur.execute("select * from hybrid_search(%s, %s::vector, %s)", (query_text, vec, match_count))
            rows = cur.fetchall()
        # Match the Supabase JSON shape: dates/timestamps as ISO strings.
        return [{k: (v.isoformat() if hasattr(v, "isoformat") else v) for k, v in r.items()} for r in rows]
    return _sb().rpc("hybrid_search", {
        "query_text": query_text, "query_embedding": query_embedding, "match_count": match_count,
    }).execute().data or []
