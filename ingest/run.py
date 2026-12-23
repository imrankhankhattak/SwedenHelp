"""Crawl -> parse -> chunk -> embed -> upsert.

Examples:
  python -m ingest.run --domain www.migrationsverket.se --limit 10
  python -m ingest.run --domain si.se --limit 5 --dry-run     # no DB writes, prints chunks
  python -m ingest.run                                         # full daily run
"""
from __future__ import annotations

import argparse
from collections import Counter, deque

from .chunk import chunk_page
from .config import SITE_NAMES, load_sources
from .crawl import Crawler, allowed, clean_url, extract_links
from .parse import _parse_date, parse_html


def ingest_domain(src: dict, crawler: Crawler, db, limit: int | None, force: bool,
                  dry_run: bool, max_pages: int) -> Counter:
    from .embed import embed  # lazy: avoids loading torch until needed

    domain, include = src["domain"], src.get("path_include") or []
    exclude = src.get("path_exclude") or []
    stats: Counter = Counter()
    print(f"\n== {domain}")

    known = {} if dry_run else db.pages_for_domain(domain)
    found: dict[str, str | None] = {}
    failed_before = len(crawler.failed_sitemaps)
    for sm in src.get("sitemaps") or []:
        found.update(crawler.sitemap_urls(sm))
    # Sites without a sitemap are crawled by following links from seeds (+ pages we already know).
    follow = bool(src.get("seeds"))
    if follow:
        for u in src["seeds"] + [u for u, r in known.items() if r.get("status") == "active"]:
            found.setdefault(clean_url(u), None)
    queue = deque(sorted((u for u in found
                          if allowed(u, domain, include, exclude) and crawler.can_fetch(u)),
                         key=lambda u: found[u] or "", reverse=True))
    seen = set(queue)
    print(f"  discovered: {len(found)} urls, {len(queue)} allowed{' (following links)' if follow else ''}")
    cap = min(limit or max_pages, max_pages)

    n = 0
    while queue and n < cap:
        url = queue.popleft()
        n += 1
        prev = known.get(url, {})
        # Removed pages have no chunks left, so a returning page must be re-embedded even if unchanged.
        refetch = force or prev.get("status") == "removed"
        res = crawler.fetch(url, domain, include, exclude,
                            None if refetch else prev.get("etag"),
                            None if refetch else prev.get("http_last_mod"))
        if res.status == 304:
            stats["unchanged"] += 1
            if not dry_run:
                db.touch(url, res.etag, res.last_modified)
            continue
        if res.status in (404, 410):
            stats["gone"] += 1
            if prev and not dry_run:
                db.mark_removed(url)
            continue
        if res.status != 200:
            stats[f"skip_{res.status}"] += 1
            continue
        if follow:
            for link in extract_links(res.html, url):
                if link not in seen and allowed(link, domain, include, exclude) and crawler.can_fetch(link):
                    seen.add(link)
                    queue.append(link)

        page = parse_html(res.html, url)
        if page is None:
            stats["no_content"] += 1
            continue
        if not refetch and prev.get("content_hash") == page.content_hash:
            stats["unchanged"] += 1
            if not dry_run:
                db.touch(url, res.etag, res.last_modified)
            continue

        # Fall back to the sitemap's lastmod when the page itself shows no date.
        if page.last_updated is None and found.get(url):
            page.last_updated = _parse_date(found[url][:10], dayfirst=False)
        chunks = chunk_page(page.markdown, page.title, SITE_NAMES.get(domain, domain))
        if dry_run:
            print(f"  [{n}] {page.title!r} lang={page.lang} updated={page.last_updated} chunks={len(chunks)}")
            for c in chunks[:2]:
                print("     ", c.text[:200].replace("\n", " | "))
            stats["changed"] += 1
            continue

        vectors = embed([c.text for c in chunks])
        db.save_changed_page(
            {"url": url, "domain": domain, "title": page.title, "lang": page.lang,
             "last_updated": page.last_updated.isoformat() if page.last_updated else None,
             "etag": res.etag, "http_last_mod": res.last_modified, "content_hash": page.content_hash},
            page.text,
            [{"url": url, "chunk_index": i, "breadcrumb": c.breadcrumb, "text": c.text, "embedding": v}
             for i, (c, v) in enumerate(zip(chunks, vectors))],
        )
        stats["new" if not prev else "changed"] += 1
        print(f"  [{n}] {'new' if not prev else 'changed'}: {page.title} ({len(chunks)} chunks)")

    # Pages that dropped out of the sitemap are retired (full runs only).
    # If any sitemap failed, `found` is incomplete and a missing URL proves nothing.
    sitemaps_ok = bool(found) and len(crawler.failed_sitemaps) == failed_before
    if not sitemaps_ok and not follow:
        print("  ! sitemap incomplete: not retiring any pages this run")
    if not limit and not dry_run and not follow and sitemaps_ok:
        for url, row in known.items():
            if url not in found and row.get("status") == "active":
                db.mark_removed(url)
                stats["removed"] += 1
    print(f"  {dict(stats)}")
    return stats


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--domain", help="only crawl this domain from sources.yaml")
    ap.add_argument("--limit", type=int, help="max pages per domain (testing)")
    ap.add_argument("--force", action="store_true", help="re-embed even if unchanged")
    ap.add_argument("--dry-run", action="store_true", help="no DB writes or embeddings")
    args = ap.parse_args()

    cfg = load_sources()
    sources = [s for s in cfg["sources"] if not args.domain or s["domain"] == args.domain]
    if not sources:
        raise SystemExit(f"Unknown domain {args.domain!r}")
    crawl_cfg = cfg["crawl"]
    crawler = Crawler(crawl_cfg["user_agent"], crawl_cfg["delay_seconds"], crawl_cfg["timeout_seconds"])
    db = None
    if not args.dry_run:
        from .db import DB
        db = DB()

    total: Counter = Counter()
    try:
        for src in sources:
            total += ingest_domain(src, crawler, db, args.limit, args.force, args.dry_run,
                                   crawl_cfg["max_pages_per_domain"])
    finally:
        crawler.close()
    print(f"\nTOTAL {dict(total)}")


if __name__ == "__main__":
    main()
