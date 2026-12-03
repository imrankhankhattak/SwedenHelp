from datetime import date

from ingest.chunk import MAX_TOKENS, approx_tokens, chunk_page, split_sections
from ingest.crawl import allowed
from ingest.parse import parse_html

LONG = " ".join(["Students must show they can support themselves during their studies."] * 12)
HTML = f"""<html lang="en"><head><title>Studies | Migrationsverket</title></head><body>
<nav>Menu Home Contact</nav>
<main><article>
<h1>Residence permit for studies</h1>
<p>{LONG}</p>
<h2>Requirements</h2>
<p>You must be admitted to full-time studies at a university in Sweden. {LONG}</p>
<h3>Comprehensive health insurance</h3>
<p>If your studies last less than one year you must have health insurance. {LONG}</p>
<h2>Fees</h2>
<p>The fee is SEK 1,500 for adults when you apply online. {LONG}</p>
<p>Last updated: 12 March 2026</p>
</article></main>
<footer>Cookies</footer></body></html>"""


def test_parse_extracts_title_lang_and_date():
    page = parse_html(HTML, "https://www.migrationsverket.se/English/x.html")
    assert page is not None
    assert page.title == "Residence permit for studies"
    assert page.lang == "en"
    assert page.last_updated == date(2026, 3, 12)
    assert "SEK 1,500" in page.text
    assert len(page.content_hash) == 64


def test_swedish_date():
    html = HTML.replace("Last updated: 12 March 2026", "Senast uppdaterad: 3 februari 2025")
    assert parse_html(html, "https://x.se/a").last_updated == date(2025, 2, 3)


def test_sections_follow_headings():
    md = "# Title\nintro\n## Requirements\nreq text\n### Insurance\nins text\n## Fees\nfee text"
    paths = [s.path for s in split_sections(md, "Title")]
    assert paths == [[], ["Requirements"], ["Requirements", "Insurance"], ["Fees"]]


def test_chunks_have_breadcrumb_and_fit_limit():
    page = parse_html(HTML, "https://www.migrationsverket.se/English/x.html")
    chunks = chunk_page(page.markdown, page.title, "Migrationsverket")
    assert chunks
    for c in chunks:
        assert c.text.startswith(c.breadcrumb)
        assert c.breadcrumb.startswith("Migrationsverket > Residence permit for studies")
        assert approx_tokens(c.text) <= MAX_TOKENS + approx_tokens(c.breadcrumb)
    assert any("Fees" in c.breadcrumb for c in chunks)


def test_long_section_is_split_with_overlap():
    body = "\n\n".join(f"Paragraph {i}. " + LONG for i in range(6))
    chunks = chunk_page(f"## Big\n{body}", "T", "Site")
    assert len(chunks) > 1
    # overlap: the tail of one chunk starts the next
    first_tail = chunks[0].text.split()[-20:]
    second_start = chunks[1].text.split("\n\n")[1]
    assert second_start.startswith("…")
    assert " ".join(first_tail) in second_start


def test_allowlist():
    inc = ["/English/"]
    assert allowed("https://www.migrationsverket.se/English/Private-individuals.html", "www.migrationsverket.se", inc)
    assert not allowed("https://www.migrationsverket.se/English/mod/x", "www.migrationsverket.se", inc, ["/english/mod"])
    assert not allowed("https://www.migrationsverket.se/Privatpersoner.html", "www.migrationsverket.se", inc)
    assert not allowed("https://evil.com/English/x", "www.migrationsverket.se", inc)
    assert not allowed("https://www.migrationsverket.se/English/form.pdf", "www.migrationsverket.se", inc)


def test_meta_modified_date_case_insensitive_and_us_format():
    base = HTML.replace("<p>Last updated: 12 March 2026</p>", "")
    sk = base.replace("<head>", '<head><meta name="DC.Date.Modified" content="2026-03-16">')
    assert parse_html(sk, "https://x.se/a").last_updated == date(2026, 3, 16)
    po = base.replace("<head>", '<head><meta property="dc:Date.Modified" content="11/05/2017 3:56:22 PM">')
    assert parse_html(po, "https://x.se/a").last_updated == date(2017, 11, 5)


def test_title_ignores_aria_hidden_duplicate():
    html = HTML.replace("<h1>Residence permit for studies</h1>",
        '<h1><span>Employers Who can you employ?</span><span aria-hidden="true">Employers Who can you employ?</span></h1>')
    assert parse_html(html, "https://x.se/a").title == "Employers Who can you employ?"


def test_rotating_teaser_list_is_stripped_but_react_content_kept():
    card = '<div><h2>Other article {i}</h2><p>Teaser text {i}.</p><a href="/x{i}.html">Read more</a></div>'
    teasers = '<div data-reactroot="">' + "".join(card.format(i=i) for i in range(3)) + "</div>"
    content = '<div data-reactroot=""><p>Bring your passport and two photos to the appointment. ' + LONG + "</p></div>"
    html = HTML.replace("<footer>", teasers + "<footer>").replace("<h2>Fees</h2>", content + "<h2>Fees</h2>")
    page = parse_html(html, "https://x.se/a")
    assert "Other article" not in page.text
    assert "Bring your passport" in page.text


def test_title_prefers_h1_aria_label():
    html = HTML.replace("<h1>Residence permit for studies</h1>",
        '<h1 aria-label="Voluntary repatriation"><span>Voluntary</span><span>Voluntary repatriation</span></h1>')
    assert parse_html(html, "https://x.se/a").title == "Voluntary repatriation"
