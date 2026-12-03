"""Extract main content, title, language and the page's own 'last updated' date."""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from datetime import date

import trafilatura
from bs4 import BeautifulSoup
from dateutil import parser as dateparser
from langdetect import LangDetectException, detect

SV_MONTHS = {
    "januari": "January", "februari": "February", "mars": "March", "april": "April",
    "maj": "May", "juni": "June", "juli": "July", "augusti": "August",
    "september": "September", "oktober": "October", "november": "November", "december": "December",
}

# Visible "last updated" labels used by the allowlisted sites (en + sv).
UPDATED_RE = re.compile(
    r"(?:last\s+updated|page\s+updated|updated|senast\s+uppdaterad|uppdaterad|"
    r"senast\s+ändrad|last\s+reviewed|granskad)\s*:?\s*"
    r"(\d{4}-\d{2}-\d{2}|\d{1,2}\s+[A-Za-zåäöÅÄÖ]+\s+\d{4}|[A-Za-z]+\s+\d{1,2},?\s+\d{4})",
    re.IGNORECASE,
)
MODIFIED_META = {  # compared lower-cased; sites vary in case and separator
    "article:modified_time", "og:updated_time", "dcterms.modified", "dc.date.modified",
    "dc:date.modified", "last-modified", "date.modified",
}


@dataclass
class ParsedPage:
    title: str
    lang: str
    last_updated: date | None
    markdown: str          # main content with '#' headings, used for chunking
    text: str              # normalised plain text, used for hashing / versions
    content_hash: str


def normalise(text: str) -> str:
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _parse_date(raw: str, dayfirst: bool = True) -> date | None:
    raw = raw.strip()
    for sv, en in SV_MONTHS.items():
        raw = re.sub(rf"\b{sv}\b", en, raw, flags=re.IGNORECASE)
    try:
        d = dateparser.parse(raw, dayfirst=dayfirst, fuzzy=True).date()
    except (ValueError, OverflowError, TypeError):
        return None
    return d if 2000 <= d.year <= date.today().year + 1 else None


def find_last_updated(soup: BeautifulSoup) -> date | None:
    # The visible label is what the agency states, so it wins over meta tags.
    m = UPDATED_RE.search(soup.get_text(" ", strip=True))
    if m and (d := _parse_date(m.group(1))):
        return d
    for tag in soup.find_all("meta", content=True):
        key = (tag.get("property") or tag.get("name") or "").lower()
        # meta values are ISO or US-style (11/15/2017), so month comes first
        if key in MODIFIED_META and (d := _parse_date(tag["content"][:25], dayfirst=False)):
            return d
    return None


def _title(soup: BeautifulSoup) -> str:
    h1 = soup.find("h1")
    if h1 and h1.get("aria-label", "").strip():  # clean label when the visual h1 is split up
        return h1["aria-label"].strip()
    if h1:
        for hidden in h1.select('[aria-hidden="true"]'):  # visual duplicate of assistive text
            hidden.decompose()
    if h1 and h1.get_text(strip=True):
        return h1.get_text(" ", strip=True)
    og = soup.find("meta", attrs={"property": "og:title"})
    if og and og.get("content"):
        return og["content"].strip()
    return soup.title.get_text(strip=True) if soup.title else ""


def _lang(soup: BeautifulSoup, text: str) -> str:
    html = soup.find("html")
    code = (html.get("lang") or "").lower()[:2] if html else ""
    if code in ("en", "sv"):
        return code
    try:
        return detect(text[:2000])
    except LangDetectException:
        return "unknown"


def _words(node) -> int:
    return len(node.get_text(" ", strip=True).split())


def _teaser_cards(root) -> list:
    """Smallest elements holding exactly one h2/h3 and exactly one link (a 'read more' card)."""
    cards = []
    for h in root.find_all(["h2", "h3"]):
        node = h.parent
        while node is not None and node is not root:
            if len(node.find_all(["h2", "h3"])) > 1:
                break
            if len(node.find_all("a", href=True)) == 1:
                cards.append(node)
                break
            node = node.parent
    return cards


def strip_teasers(soup: BeautifulSoup) -> None:
    """Remove client-rendered 'related articles' lists. They rotate between requests,
    which would make every fetch look like a content change. Real React-rendered
    content (accordions, tabs) is kept: it isn't made of heading+single-link cards."""
    for root in soup.select("[data-reactroot]"):
        total = _words(root)
        cards = _teaser_cards(root)
        if total and len(cards) >= 2 and sum(_words(c) for c in cards) >= 0.9 * total:
            root.decompose()


SKIP_TAGS = {"script", "style", "noscript", "svg", "nav", "aside", "header", "footer",
             "form", "button", "select", "input", "iframe", "template", "h1"}
BLOCK_TAGS = {"p", "li", "dt", "dd", "blockquote", "figcaption", "pre"}
UI_WORDS = {"listen", "lyssna", "print", "skriv ut", "share", "dela", "read aloud", "menu", "meny"}
HEADINGS = {"h2": 2, "h3": 3, "h4": 4, "h5": 4, "h6": 4}


def _inline(node) -> str:
    return re.sub(r"\s+", " ", node.get_text(" ", strip=True)).strip()


def main_to_markdown(main) -> str:
    """Convert a page's <main> element to markdown with ## headings, keeping lists and tables."""
    lines: list[str] = []

    def walk(node):
        for child in node.children:
            name = getattr(child, "name", None)
            if name is None:  # bare text directly inside a container
                text = re.sub(r"\s+", " ", str(child)).strip()
                if len(text) > 1 and text.lower() not in UI_WORDS and child.__class__.__name__ == "NavigableString":
                    lines.append(text)
                continue
            if name in SKIP_TAGS or child.get("aria-hidden") == "true" or child.has_attr("hidden"):
                continue
            if name in HEADINGS:
                if text := _inline(child):
                    lines.append(f"\n{'#' * HEADINGS[name]} {text}\n")
            elif name == "table":
                for row in child.find_all("tr"):
                    cells = [_inline(c) for c in row.find_all(["th", "td"])]
                    if any(cells):
                        lines.append("| " + " | ".join(cells) + " |")
                lines.append("")
            elif name in BLOCK_TAGS and not child.find(list(BLOCK_TAGS | set(HEADINGS) | {"table", "ul", "ol"})):
                text = _inline(child)
                link = child.find("a")
                # a list item that is only a short link is navigation (tabs, "related pages")
                if name == "li" and link and _inline(link) == text and len(text.split()) <= 6:
                    continue
                if text and text.lower() not in UI_WORDS:
                    lines.append(("- " if name == "li" else "") + text + "\n")
            else:
                walk(child)

    walk(main)
    return "\n".join(lines)


def parse_html(html: str, url: str) -> ParsedPage | None:
    soup = BeautifulSoup(html, "lxml")
    title = _title(soup)
    last_updated = find_last_updated(soup)
    strip_teasers(soup)
    main = soup.find("main")
    markdown = main_to_markdown(main) if main else ""
    if len(markdown.split()) < 30:  # no usable <main>: fall back to heuristic extraction
        markdown = trafilatura.extract(
            str(soup), url=url, output_format="markdown", include_tables=True,
            include_links=False, include_comments=False,
        ) or ""
    if len(markdown.split()) < 30:
        return None
    markdown = normalise(markdown)
    text = normalise(re.sub(r"^#+\s*", "", markdown, flags=re.MULTILINE))
    return ParsedPage(
        title=title,
        lang=_lang(soup, text),
        last_updated=last_updated,
        markdown=markdown,
        text=text,
        content_hash=sha256(text),
    )
