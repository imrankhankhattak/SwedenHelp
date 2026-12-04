"""SwedenHelp Gradio app (Render entrypoint)."""
from __future__ import annotations

import os

import gradio as gr

from rag.answer import NO_SOURCES, clean_citations, format_sources, generate
from rag.retrieve import search

DESCRIPTION = (
    "Ask about residence permits, studying, work, taxes, personal numbers, benefits or ID cards in Sweden. "
    "Answers come only from official Swedish government websites, with links and dates. Works best with questions in English. "
    "**Not legal advice. Always confirm with the authority before acting.**"
)
EXAMPLES = [
    "How do I apply for a work permit?",
    "How do I get a Swedish personal identity number?",
    "Can I work while studying in Sweden?",
    "How do I apply for an ID card if I'm not a Swedish citizen?",
]


def _text(content) -> str:
    """Gradio message content may be a string or a list of parts."""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return " ".join(p.get("text", "") for p in content if isinstance(p, dict))
    return ""


def _strip_sources(text: str) -> str:
    return text.split("\n\n**Sources**")[0]


def respond(message: str, history: list[dict]):
    message = (message or "").strip()
    if not message:
        return
    turns = [{"role": m["role"], "content": _strip_sources(_text(m["content"]))}
             for m in history if m.get("role") in ("user", "assistant")]
    # Short follow-ups ("and for students?") need the previous question to retrieve well.
    prev_q = next((t["content"] for t in reversed(turns) if t["role"] == "user"), "")
    query = f"{prev_q}\n{message}" if prev_q and len(message.split()) < 8 else message

    yield "_Searching official sources…_"
    hits = search(query)
    if not hits:
        yield NO_SOURCES
        return
    answer = ""
    for piece in generate(message, hits, turns):
        answer += piece
        yield clean_citations(answer)
    answer = clean_citations(answer)
    yield answer + format_sources(answer, hits)


demo = gr.ChatInterface(
    respond,
    title="SwedenHelp 🇸🇪",
    description=DESCRIPTION,
    examples=EXAMPLES,
    cache_examples=False,
)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
