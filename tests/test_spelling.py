from types import SimpleNamespace

import pytest

import app
from rag import spelling
from tests.test_rag import _hit


def hit(score):
    h = _hit("https://a")
    h.score = score
    return h


def fake_llm(monkeypatch, reply):
    def create(**_):
        if isinstance(reply, Exception):
            raise reply
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=reply))])
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create)))
    client.with_options = lambda **_: client
    monkeypatch.setattr(spelling, "_groq_client", lambda: client)


@pytest.mark.parametrize("reply,expected", [
    ("personal number", "personal number"),
    ("persnal numbr", None),                                # unchanged
    ("You can apply for one at Skatteverket.", None),       # answered instead of correcting
    ("personal\nnumber", None),                             # changed the line structure
    ("", None),
    (RuntimeError("rate limit"), None),
])
def test_correct_spelling(monkeypatch, reply, expected):
    fake_llm(monkeypatch, reply)
    assert spelling.correct_spelling("persnal numbr") == expected


def setup(monkeypatch, scores, fixed):
    searched = []

    def search(q):
        searched.append(q)
        s = scores[q]
        if isinstance(s, Exception):
            raise s
        return [hit(s)] if s else []
    monkeypatch.setattr(spelling, "search", search)
    monkeypatch.setattr(spelling, "correct_spelling", lambda q: fixed)
    return searched


def test_strong_results_skip_the_check(monkeypatch):
    searched = setup(monkeypatch, {"typo": 0.9}, "fixed")
    assert spelling.search_corrected("typo")[1] is None and searched == ["typo"]


@pytest.mark.parametrize("retry,used", [(0.9, True), (0.1, False), (RuntimeError("down"), False)])
def test_retry_is_used_only_if_better(monkeypatch, retry, used):
    setup(monkeypatch, {"typo": 0.2, "fixed": retry}, "fixed")
    hits, fixed = spelling.search_corrected("typo")
    assert (fixed, hits[0].score) == (("fixed", 0.9) if used else (None, 0.2))


def test_chat_shows_correction_and_keeps_it_out_of_history(monkeypatch):
    asked = []
    monkeypatch.setattr(app, "search_corrected", lambda q: ([hit(0.9)], "personal number"))
    monkeypatch.setattr(app, "generate", lambda m, h, t: asked.append(m) or iter(["Apply [1]."]))
    out = list(app.respond("persnal numbr", []))[-1]
    assert out.startswith("_Showing results for: personal number_\n\nApply [1].")
    assert asked == ["personal number"] and app._strip_extras(out) == "Apply [1]."
