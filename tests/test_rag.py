from rag.answer import clean_citations, format_sources
from rag.retrieve import Hit, keyword_query


def _hit(url, title="T"):
    return Hit(url=url, title=title, site="Migrationsverket", breadcrumb="", text="",
               last_updated="2026-11-24", fetched_at="2026-12-03T10:00:00+00:00", score=0.9)


def test_keyword_query_drops_stopwords():
    assert keyword_query("How do I apply for a work permit?") == "apply or work or permit"
    assert keyword_query("Hur ansöker jag om personnummer?") == "ansöker or personnummer"


def test_clean_citations():
    assert clean_citations("Fee is SEK 2 000【5†L1-L4】.") == "Fee is SEK 2 000[5]."


def test_format_sources_only_cited_and_deduped():
    hits = [_hit("https://a", "A"), _hit("https://b", "B"), _hit("https://a", "A")]
    out = format_sources("x [1] y [3] z [9]", hits)
    assert "[A](https://a)" in out and "https://b" not in out
    assert out.count("https://a") == 1 and "page updated 2026-11-24 · checked 2026-12-03" in out
    assert format_sources("no citations", hits) == ""
