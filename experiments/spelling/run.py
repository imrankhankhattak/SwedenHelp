"""Does correct-and-retry help misspelled questions without disturbing clean ones? (live search + Groq)

Usage (from repo root):  python -m experiments.spelling.run
"""
import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from statistics import median

import ingest.config  # noqa: F401  (loads .env)
from rag import db
from rag import spelling
from rag.spelling import WEAK_SCORE, search_corrected

search = spelling.search = lru_cache(maxsize=None)(spelling.search)  # each query hits the APIs once
ask, llm_times, llm_failures = spelling._ask_llm, [], []
llm_lock = threading.Lock()  # one call at a time, so waiting threads don't race for the same free slot


def timed_ask(query):
    """The eval sends a burst no real user would, so wait out Groq's limit (10/min) instead of skipping."""
    with llm_lock:
        return _paced_ask(query)


def _paced_ask(query):
    for attempt in range(6):
        t = time.monotonic()
        try:
            out = ask(query)
        except Exception as e:
            if getattr(e, "status_code", None) == 429 and attempt < 5:
                time.sleep(float(e.response.headers.get("retry-after", 5)) + 1)
                continue
            llm_failures.append(type(e).__name__)
            raise
        llm_times.append(time.monotonic() - t)
        return out


spelling._ask_llm = timed_ask

HERE = Path(__file__).parent


def load(path):
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def found(hits, row):
    return any(h.url in row["relevant_urls"] for h in hits)


def typo_case(row):
    clean, before = search(row["question"]), search(row["typo"])
    after, fixed = search_corrected(row["typo"])
    return {"typo": row["typo"], "fixed": fixed, "clean": found(clean, row), "before": found(before, row),
            "after": found(after, row), "empty_before": not before, "empty_after": not after,
            "top_before": before[0].score if before else 0, "top_after": after[0].score if after else 0}


def clean_case(row):
    before = search(row["question"])
    after, fixed = search_corrected(row["question"])
    return {"question": row["question"], "fixed": fixed, "before": found(before, row), "after": found(after, row),
            "weak": (before[0].score if before else 0) < WEAK_SCORE}


if __name__ == "__main__":
    if db.backend() == "supabase":
        db._sb()  # create the shared client before threads start
    with ThreadPoolExecutor(4) as pool:
        typos = list(pool.map(typo_case, load(HERE / "typos_en.jsonl")))
        clean = list(pool.map(clean_case, load(HERE.parent / "chunking" / "eval_en.jsonl")))
    for r in typos:
        print(f"{r['top_before']:.3f} -> {r['top_after']:.3f}  {r['before']:d}->{r['after']:d}  {r['typo']!r} => {r['fixed']!r}")
    n = len(typos)
    print(f"\nMisspelled ({n}): right page in top 6: clean spelling {sum(r['clean'] for r in typos)}, "
          f"before {sum(r['before'] for r in typos)}, after {sum(r['after'] for r in typos)}; "
          f"empty before {sum(r['empty_before'] for r in typos)}, after {sum(r['empty_after'] for r in typos)}")
    print(f"Clean ({len(clean)}): right page before {sum(r['before'] for r in clean)}, after {sum(r['after'] for r in clean)}; "
          f"spelling check ran on {sum(r['weak'] for r in clean)}")
    if llm_times:
        print(f"Spelling calls: {len(llm_times)} ok, median {median(llm_times):.2f}s, max {max(llm_times):.2f}s; "
              f"{len(llm_failures)} failed {llm_failures[:2]}")
    print("Clean questions changed:", [(r["question"], r["fixed"]) for r in clean if r["fixed"]])
    out = HERE / "results" / f"{datetime.now():%Y%m%d-%H%M}.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"spell_model": spelling.SPELL_MODEL, "weak_score": WEAK_SCORE, "llm_times": llm_times,
                               "llm_failures": llm_failures, "typos": typos, "clean": clean}, indent=1, ensure_ascii=False))
    print("Saved", out)
