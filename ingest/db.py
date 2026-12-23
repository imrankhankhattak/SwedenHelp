"""Thin Supabase wrapper for the ingest tables."""
from __future__ import annotations

import functools
import time
from datetime import datetime, timezone

import httpx

from supabase import Client, create_client

from .config import env


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def retry(fn):
    """Retry DB calls on network errors (wifi drop, DNS blip) instead of killing a long crawl."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        for wait in (5, 15, 45, 120, 300):
            try:
                return fn(*args, **kwargs)
            except httpx.TransportError as e:
                print(f"  db network error ({e!r}), retrying in {wait}s")
                time.sleep(wait)
        return fn(*args, **kwargs)
    return wrapper


class DB:
    def __init__(self):
        self.sb: Client = create_client(
            env("SUPABASE_URL").rstrip("/").removesuffix("/rest/v1"), env("SUPABASE_KEY"))

    @retry
    def pages_for_domain(self, domain: str) -> dict[str, dict]:
        rows, start, size = {}, 0, 1000
        while True:
            res = (self.sb.table("pages").select("url,etag,http_last_mod,content_hash,status")
                   .eq("domain", domain).range(start, start + size - 1).execute())
            rows.update({r["url"]: r for r in res.data})
            if len(res.data) < size:
                return rows
            start += size

    @retry
    def touch(self, url: str, etag: str | None, last_mod: str | None):
        self.sb.table("pages").update(
            {"fetched_at": now(), "etag": etag, "http_last_mod": last_mod, "status": "active"}
        ).eq("url", url).execute()

    @retry
    def mark_removed(self, url: str):
        # Status first: if we crash in between, the page is hidden from search and re-embedded if it returns.
        self.sb.table("pages").update({"status": "removed", "fetched_at": now()}).eq("url", url).execute()
        self.sb.table("chunks").delete().eq("url", url).execute()

    @retry
    def save_changed_page(self, page: dict, text: str, chunks: list[dict]):
        """Upsert page, replace its chunks, and record a version.

        The hash and HTTP validators are written last, so an interrupted save is redone on the next run.
        """
        validators = {k: page[k] for k in ("content_hash", "etag", "http_last_mod")}
        ts = now()
        self.sb.table("pages").upsert({**page, **dict.fromkeys(validators), "fetched_at": ts, "changed_at": ts, "status": "active"}).execute()
        self.sb.table("chunks").delete().eq("url", page["url"]).execute()
        for i in range(0, len(chunks), 50):
            self.sb.table("chunks").insert(chunks[i:i + 50]).execute()
        self.sb.table("page_versions").insert(
            {"url": page["url"], "content_hash": page["content_hash"], "text": text}
        ).execute()
        self.sb.table("pages").update(validators).eq("url", page["url"]).execute()
