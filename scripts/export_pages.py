"""Export the latest raw text of every active English page to data/pages_en.jsonl (for the Kaggle chunking notebook).

Usage: python -m scripts.export_pages
"""
from __future__ import annotations

import json

from ingest.config import ROOT, SITE_NAMES
from ingest.db import DB

PAGE = 1000


def fetch_all(query_fn) -> list[dict]:
    rows, start = [], 0
    while True:
        batch = query_fn().range(start, start + PAGE - 1).execute().data
        rows += batch
        if len(batch) < PAGE:
            return rows
        start += PAGE


def main():
    sb = DB().sb
    pages = fetch_all(lambda: sb.table("pages").select("url,domain,title,last_updated")
                      .eq("status", "active").eq("lang", "en").order("url"))
    by_url = {p["url"]: p for p in pages}
    versions = fetch_all(lambda: sb.table("page_versions").select("url,text,captured_at")
                         .order("captured_at", desc=True).order("id", desc=True))

    out = ROOT / "data" / "pages_en.jsonl"
    out.parent.mkdir(exist_ok=True)
    seen = set()
    with open(out, "w", encoding="utf-8") as f:
        for v in versions:  # newest first: keep the first version seen per URL
            p = by_url.get(v["url"])
            if not p or v["url"] in seen:
                continue
            seen.add(v["url"])
            f.write(json.dumps({**p, "site_name": SITE_NAMES.get(p["domain"], p["domain"]),
                                "text": v["text"]}, ensure_ascii=False) + "\n")
    print(f"{len(seen)} / {len(pages)} English pages written to {out}")


if __name__ == "__main__":
    main()
