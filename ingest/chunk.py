"""Structure-aware chunking: split at headings, then recursively by paragraph/sentence.

Token counts are approximated as words * 1.3 so no tokenizer is needed here.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

MAX_TOKENS = 500
OVERLAP = 0.15
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")
SENTENCE_RE = re.compile(r"(?<=[.!?])\s+(?=[A-ZÅÄÖ0-9])")


@dataclass
class Chunk:
    breadcrumb: str
    text: str            # breadcrumb + body: this is what gets embedded


def approx_tokens(text: str) -> int:
    return int(len(text.split()) * 1.3)


@dataclass
class _Section:
    path: list[str]      # heading trail below the page title
    body: str


def split_sections(markdown: str, title: str) -> list[_Section]:
    """Group content under its H2/H3 trail. H1 (page title) and H4+ don't start sections."""
    sections: list[_Section] = []
    path: list[str] = []
    buf: list[str] = []

    def flush():
        body = "\n".join(buf).strip()
        if body:
            sections.append(_Section(list(path), body))
        buf.clear()

    for line in markdown.splitlines():
        m = HEADING_RE.match(line)
        level = len(m.group(1)) if m else 0
        heading = m.group(2).strip() if m else ""
        if m and level in (2, 3) and heading.lower() != title.lower():
            flush()
            path = path[:level - 2] + [heading]
        elif m and level == 1:
            flush()
            path = []
        else:
            buf.append(f"**{heading}**" if m else line)
    flush()
    return sections


def _split_units(text: str) -> list[str]:
    """Break text into the largest units that fit: paragraphs, then sentences, then words."""
    if approx_tokens(text) <= MAX_TOKENS:
        return [text]
    paras = [p for p in text.split("\n\n") if p.strip()]
    if len(paras) > 1:
        return [u for p in paras for u in _split_units(p)]
    sentences = SENTENCE_RE.split(text)
    if len(sentences) > 1:
        return [u for s in sentences for u in _split_units(s)]
    words = text.split()
    step = int(MAX_TOKENS / 1.3)
    return [" ".join(words[i:i + step]) for i in range(0, len(words), step)]


def _pack(units: list[str]) -> list[str]:
    """Greedily pack units into chunks of <= MAX_TOKENS, carrying ~15% overlap."""
    chunks: list[str] = []
    current: list[str] = []
    for unit in units:
        if current and approx_tokens("\n\n".join(current + [unit])) > MAX_TOKENS:
            chunks.append("\n\n".join(current))
            # carry trailing units as overlap
            carry: list[str] = []
            for u in reversed(current):
                if approx_tokens("\n\n".join([u] + carry)) > MAX_TOKENS * OVERLAP:
                    break
                carry.insert(0, u)
            if not carry:  # last unit is bigger than the overlap budget: carry its tail words
                tail_words = int(MAX_TOKENS * OVERLAP / 1.3)
                carry = ["… " + " ".join(current[-1].split()[-tail_words:])]
            current = carry
        current.append(unit)
    if current:
        chunks.append("\n\n".join(current))
    return chunks


def chunk_page(markdown: str, title: str, site_name: str) -> list[Chunk]:
    sections = split_sections(markdown, title)
    # Merge consecutive small sections under the same H2 so we don't embed one-liners alone.
    merged: list[_Section] = []
    for s in sections:
        prev = merged[-1] if merged else None
        same_parent = prev is not None and prev.path[:1] == s.path[:1]
        if same_parent and approx_tokens(prev.body + s.body) <= MAX_TOKENS:
            sub = f"**{s.path[-1]}**\n" if len(s.path) > len(prev.path[:1]) else ""
            prev.body = f"{prev.body}\n\n{sub}{s.body}"
            prev.path = prev.path[:1]
        else:
            merged.append(_Section(list(s.path), s.body))

    out: list[Chunk] = []
    for s in merged:
        crumb = " > ".join([site_name, title, *s.path]) if title else " > ".join([site_name, *s.path])
        for body in _pack(_split_units(s.body)):
            out.append(Chunk(breadcrumb=crumb, text=f"{crumb}\n\n{body}"))
    return out
