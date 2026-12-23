"""Sitemap discovery and polite conditional fetching, restricted to the allowlist."""
from __future__ import annotations

import gzip
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit, urlunsplit
from urllib.robotparser import RobotFileParser

import httpx
from bs4 import BeautifulSoup

SKIP_EXT = (".pdf", ".doc", ".docx", ".xls", ".xlsx", ".zip", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".mp4")


@dataclass
class FetchResult:
    status: int                  # 200, 304, 404, ... (0 = network error / blocked)
    url: str
    html: str = ""
    etag: str | None = None
    last_modified: str | None = None


def clean_url(url: str) -> str:
    p = urlsplit(url.strip())
    return urlunsplit((p.scheme or "https", p.netloc.lower(), p.path, "", ""))


def allowed(url: str, domain: str, path_include: list[str], path_exclude: list[str] = ()) -> bool:
    p = urlsplit(url)
    if p.scheme not in ("http", "https") or p.netloc.lower() != domain:
        return False
    if p.path.lower().endswith(SKIP_EXT):
        return False
    path = p.path.lower()
    if any(path.startswith(x.lower()) for x in path_exclude):
        return False
    return not path_include or any(path.startswith(x.lower()) for x in path_include)


def extract_links(html: str, base_url: str) -> list[str]:
    soup = BeautifulSoup(html, "lxml")
    return [clean_url(urljoin(base_url, a["href"])) for a in soup.find_all("a", href=True)
            if not a["href"].startswith(("mailto:", "tel:", "javascript:", "#"))]


class Crawler:
    def __init__(self, user_agent: str, delay: float, timeout: float):
        self.delay = delay
        self.user_agent = user_agent
        self.client = httpx.Client(headers={"User-Agent": user_agent}, timeout=timeout,
                                   follow_redirects=True)
        self._robots: dict[str, RobotFileParser] = {}
        self._last_request = 0.0
        self.failed_sitemaps: list[str] = []

    def close(self):
        self.client.close()

    def _wait(self):
        gap = time.monotonic() - self._last_request
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last_request = time.monotonic()

    def _get(self, url: str, headers: dict | None = None) -> httpx.Response | None:
        self._wait()
        try:
            return self.client.get(url, headers=headers or {})
        except httpx.HTTPError as e:
            print(f"  ! fetch error {url}: {e}")
            return None

    def can_fetch(self, url: str) -> bool:
        host = urlsplit(url).netloc
        if host not in self._robots:
            rp = RobotFileParser()
            r = self._get(f"https://{host}/robots.txt")
            rp.parse(r.text.splitlines() if r is not None and r.status_code == 200 else [])
            self._robots[host] = rp
        return self._robots[host].can_fetch(self.user_agent, url)

    def sitemap_urls(self, sitemap: str, depth: int = 0) -> dict[str, str | None]:
        """Return {url: lastmod} from a sitemap or sitemap index (recursive)."""
        r = self._get(sitemap)
        if r is None or r.status_code != 200:
            print(f"  ! sitemap unavailable: {sitemap} ({r.status_code if r is not None else 'error'})")
            self.failed_sitemaps.append(sitemap)
            return {}
        body = r.content
        if body[:2] == b"\x1f\x8b":  # .xml.gz sitemaps
            body = gzip.decompress(body)
        soup = BeautifulSoup(body, "xml")
        out: dict[str, str | None] = {}
        if not soup.find(["sitemapindex", "urlset"]):  # e.g. a maintenance page served with 200
            print(f"  ! not a sitemap: {sitemap}")
            self.failed_sitemaps.append(sitemap)
            return {}
        if soup.find("sitemapindex") and depth < 3:
            for loc in soup.select("sitemap > loc"):
                out.update(self.sitemap_urls(loc.get_text(strip=True), depth + 1))
            return out
        for node in soup.find_all("url"):
            loc = node.find("loc")
            if loc:
                lastmod = node.find("lastmod")
                out[clean_url(loc.get_text(strip=True))] = lastmod.get_text(strip=True) if lastmod else None
        return out

    def fetch(self, url: str, domain: str, path_include: list[str], path_exclude: list[str],
              etag: str | None = None, last_modified: str | None = None) -> FetchResult:
        if not self.can_fetch(url):
            print(f"  ! robots.txt disallows {url}")
            return FetchResult(0, url)
        headers = {}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        r = self._get(url, headers)
        if r is None:
            return FetchResult(0, url)
        final = clean_url(str(r.url))
        # A redirect off the allowlist is treated as gone: we never index external pages.
        if not allowed(final, domain, path_include, path_exclude):
            return FetchResult(404, url)
        if r.status_code == 304:
            return FetchResult(304, url, etag=etag, last_modified=last_modified)
        if r.status_code != 200 or "html" not in r.headers.get("content-type", ""):
            return FetchResult(r.status_code if r.status_code != 200 else 415, url)
        return FetchResult(200, url, r.text, r.headers.get("etag"), r.headers.get("last-modified"))
