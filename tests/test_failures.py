"""Outages and interrupted runs must not lose pages or crash the chat."""
from types import SimpleNamespace

import pytest

import app
import ingest.embed
from ingest.crawl import Crawler, FetchResult
from ingest.db import DB
from ingest.parse import parse_html
from ingest.run import ingest_domain
from tests.test_ingest import HTML

A, B = "https://x.se/a", "https://x.se/b"
SRC = {"domain": "x.se", "sitemaps": ["https://x.se/sitemap.xml"]}
SITEMAP = f"<urlset><url><loc>{A}</loc></url></urlset>"


class FakeDB:
    def __init__(self, known):
        self.known, self.removed, self.saved, self.touched = known, [], [], []

    def pages_for_domain(self, domain):
        return self.known

    def mark_removed(self, url):
        self.removed.append(url)

    def touch(self, url, *_):
        self.touched.append(url)

    def save_changed_page(self, page, text, chunks):
        self.saved.append((page["url"], len(chunks)))


def run(monkeypatch, known, status=200, body=SITEMAP):
    crawler = Crawler("test", 0, 1)
    monkeypatch.setattr(crawler, "_get", lambda url, headers=None: None if status is None else
                        SimpleNamespace(status_code=status, content=body.encode()))
    monkeypatch.setattr(crawler, "can_fetch", lambda url: True)
    monkeypatch.setattr(crawler, "fetch", lambda url, d, i, e, etag=None, mod=None:
                        FetchResult(304, url) if etag else FetchResult(200, url, HTML, "etag"))
    monkeypatch.setattr(ingest.embed, "embed", lambda texts: [[0.0]] * len(texts))
    db = FakeDB(known)
    ingest_domain(SRC, crawler, db, None, False, False, 100)
    crawler.close()
    return db


def page(status="active"):
    return {"status": status, "etag": "etag", "content_hash": parse_html(HTML, A).content_hash}


@pytest.mark.parametrize("status,body", [(None, ""), (503, ""), (200, "<html>Maintenance</html>"),
                                         (200, "<urlset></urlset>")])
def test_sitemap_failure_retires_nothing(monkeypatch, status, body):
    assert run(monkeypatch, {A: page(), B: page()}, status, body).removed == []


def test_page_missing_from_good_sitemap_is_retired(monkeypatch):
    db = run(monkeypatch, {A: page(), B: page()})
    assert db.removed == [B] and db.touched == [A]


def test_returning_page_is_reembedded_even_if_unchanged(monkeypatch):
    db = run(monkeypatch, {A: page("removed")})
    assert db.touched == [] and db.saved[0][0] == A and db.saved[0][1] > 0


class FakeSB:
    """Records writes; optionally fails when chunks are inserted."""
    def __init__(self, fail=False):
        self.fail, self.page, self.ops = fail, {}, []

    def table(self, name):
        def op(kind):
            def call(data=None):
                self.ops.append((name, kind))
                if self.fail and (name, kind) == ("chunks", "insert"):
                    raise RuntimeError("crash")
                if name == "pages":
                    self.page.update(data)
                return q
            return call
        q = SimpleNamespace(eq=lambda *a: q, execute=lambda: None,
                            **{k: op(k) for k in ("insert", "update", "upsert", "delete")})
        return q


def save(sb):
    db = DB.__new__(DB)
    db.sb = sb
    db.save_changed_page({"url": A, "content_hash": "h", "etag": "e", "http_last_mod": "m"}, "t", [{"url": A}])


def test_interrupted_save_leaves_no_hash():
    sb = FakeSB(fail=True)
    with pytest.raises(RuntimeError):
        save(sb)
    assert sb.page["content_hash"] is None and sb.page["etag"] is None
    ok = FakeSB()
    save(ok)
    assert ok.page["content_hash"] == "h" and ok.page["etag"] == "e" and ok.ops[-1] == ("pages", "update")


def boom(*_):
    raise RuntimeError("down")
    yield


def partial(*_):
    yield "Partial"
    raise RuntimeError("down")


def test_chat_survives_outages(monkeypatch):
    def search_down(q):
        raise RuntimeError("down")
    monkeypatch.setattr(app, "search_corrected", search_down)
    assert list(app.respond("hi", []))[-1] == app.UNAVAILABLE
    monkeypatch.setattr(app, "search_corrected", lambda q: ([object()], None))
    monkeypatch.setattr(app, "generate", boom)
    assert list(app.respond("hi", []))[-1] == app.UNAVAILABLE
    monkeypatch.setattr(app, "generate", partial)
    last = list(app.respond("hi", []))[-1]
    assert last.startswith("Partial") and "interrupted" in last
