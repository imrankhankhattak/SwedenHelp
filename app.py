"""SwedenHelp Gradio app (Render entrypoint)."""
from __future__ import annotations

import os
import re

import gradio as gr

from rag.answer import NO_SOURCES, clean_citations, format_sources, generate
from rag.spelling import search_corrected

DESCRIPTION = (
    "Ask about residence permits, studying, work, taxes, personal numbers, benefits or ID cards in Sweden. "
    "Answers come only from official Swedish government websites, with links and dates. Works best with questions in English. "
    "**Not legal advice. Always confirm with the authority before acting.**"
)
UNAVAILABLE = "Sorry, something went wrong on our side. Please try again in a minute."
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


def _strip_extras(text: str) -> str:
    """Drop the spelling notice and source list, so history holds only the answer."""
    return re.sub(r"^_Showing results for: .*_\n\n", "", text).split("\n\n**Sources**")[0]


def respond(message: str, history: list[dict]):
    message = (message or "").strip()
    if not message:
        return
    turns = [{"role": m["role"], "content": _strip_extras(_text(m["content"]))}
             for m in history if m.get("role") in ("user", "assistant")]
    # Short follow-ups ("and for students?") need the previous question to retrieve well.
    prev_q = next((t["content"] for t in reversed(turns) if t["role"] == "user"), "")
    query = f"{prev_q}\n{message}" if prev_q and len(message.split()) < 8 else message

    yield "_Searching official sources…_"
    try:
        hits, fixed = search_corrected(query)
    except Exception as e:  # Cloudflare or database outage
        print(f"search failed: {e!r}")
        yield UNAVAILABLE
        return
    if not hits:
        yield NO_SOURCES
        return
    notice = ""
    if fixed:
        corrected = fixed.splitlines()[-1].strip()  # the line before it is the previous question
        if corrected.lower() != message.splitlines()[-1].strip().lower():
            notice = f"_Showing results for: {corrected}_\n\n"
            message = "\n".join([*message.splitlines()[:-1], corrected])
    answer = ""
    try:
        for piece in generate(message, hits, turns):
            answer += piece
            yield notice + clean_citations(answer)
    except Exception as e:  # every LLM provider failed
        print(f"generate failed: {e!r}")
        if not answer:
            yield UNAVAILABLE
            return
        answer += "\n\n_(answer interrupted, please ask again)_"
    answer = clean_citations(answer)
    yield notice + answer + format_sources(answer, hits)


demo = gr.ChatInterface(
    respond,
    title="SwedenHelp 🇸🇪",
    description=DESCRIPTION,
    examples=EXAMPLES,
    cache_examples=False,
)

if __name__ == "__main__":
    demo.launch(server_name="0.0.0.0", server_port=int(os.environ.get("PORT", 7860)))
