# Experiment tracker

The single place to see what has been tried, what's next, and what still needs acting on. Update it **every time** you plan, run or conclude an experiment. Details live in each experiment's own `README.md`; this file is the index and the to-do list.

## Status board
| ID | Experiment | Folder | Status | Runs | Headline result | Decision |
|---|---|---|---|---|---|---|
| E1 | Chunking params vs retrieval (9 configs, dense + hybrid, bge-m3) | [chunking/](chunking/) | ✅ done 2026-12-07 | `20261207-0046-kaggle`, `20261212-0915-colab` (Colab rerun: identical) | Best: fixed-500 +title dense, MRR@10 **0.634** vs prod 0.517 | Don't change prod yet; confirm with the reranker first (E3) |
| E2 | Fixed-window size sweep + structure chunks merged to ~500 tokens | chunking/ | 📋 planned | | | |
| E3 | Add reranker (`bge-reranker-v2-m3`, top 50) and re-check hybrid vs dense | chunking/ | 📋 planned | | | |
| E4 | Query-side fixes for hard questions: glossary, LLM rewrite, HyDE | new folder `query-rewrite/` | 📋 planned | | | |
| E5 | Grow eval set to ~100 questions (+ real user queries) | chunking/ | 📋 planned | | | New `eval_sha`: old runs aren't comparable |
| E6 | Other embedding models (e5-large, bge-small) | chunking/ | 💡 idea | | | |

Status key: 💡 idea → 📋 planned → 🏃 running → ✅ done · ⛔ dropped (say why in the Notes column of the experiment's README).

## Findings waiting to be acted on
Conclusions that would change production. They stay here until they've been applied or rejected.

| From | Finding | Proposed change | Blocked by | Status |
|---|---|---|---|---|
| E1 | Page title in the chunk text adds about +0.08 MRR | Keep the breadcrumb (prod already does this) | none | ✅ already in prod |
| E1 | Fixed 500-token window + title beats heading-aware chunks (+0.117 MRR, CI +0.04…+0.20) | Switch `ingest/chunk.py`, then re-ingest | E2 (best size), E3 (holds after rerank?) | ⏳ open |
| E1 | Hybrid (BM25 + RRF) is worse than dense alone (−0.10 MRR) | Drop or down-weight FTS in `hybrid_search()` | E3: prod uses Postgres FTS + reranker, not tested yet | ⏳ open |
| E1 | 4 hard questions missed in every config: job seeker visa, PR, short-stay tax ID, girlfriend on a work visa | Query rewriting or a glossary | E4 | ⏳ open |

## Gotchas / known issues
- **The database has no headings.** `page_versions.text` is plain text, but production chunks `page.markdown`. Experiments must re-fetch pages to get the markdown (done; cached in `data/pages_md.jsonl`, fetched 2026-12-07). Consider storing the markdown in the database.
- **This BM25 is not production's Postgres FTS.** Hybrid numbers are close to production's, not identical.
- **46 questions is a small set.** A difference under about 0.05 MRR is noise. Use the paired bootstrap, not eyeballing.
- **Different `eval_sha` values can't be compared.** Changing `eval_en.jsonl` starts a new baseline: re-run the prod config first.
- **Embedding locally overheats the laptop.** About 18 min per config on Apple's GPU (`mps`). Run on Colab (T4) instead.

- **Colab and Kaggle give identical results.** `20261212-0915-colab` re-ran E1 and every metric and top-1 page matched, so runs from either platform can be compared directly.
- **Kaggle GPU queue stalls (Dec 2026).** T4/P100 runs sat in "Queued" for hours; it's a known Kaggle-side issue. Colab is now the default; the notebook supports both (and local).

## Assets
| What | Where | Notes |
|---|---|---|
| English pages (plain text) | `data/pages_en.jsonl` | `python -m scripts.export_pages` |
| Fetched markdown | `data/pages_md.jsonl` | Created by notebook section 0. Lets later runs skip the ~11 min fetch |
| bge-m3 embedding cache | `data/emb_cache/bge-m3.pkl` | Upload it to Drive `MyDrive/swedenhelp/` (or Kaggle) to skip configs already embedded |
| Upload bundle | `~/Desktop/kaggle-upload/` → Drive `MyDrive/swedenhelp/` (Colab) or a private Kaggle dataset | Refresh it after re-exporting pages |
| Eval set | `chunking/eval_en.jsonl` (eval `fc402577`) | `python -m scripts.build_eval` |

## Checklist for every run
1. Add or update the row on the status board (status 🏃).
2. Set `NOTES` in the notebook's last cell to say what changed.
3. Run on Colab (or Kaggle), then copy `results/<RUN_ID>/` (on Colab it's in Drive `MyDrive/swedenhelp/results/`) into the experiment's `results/` and add its rows to `results/runs.csv` (don't overwrite earlier rows).
4. `python experiments/chunking/compare.py --across "MRR@10" --mode dense` to compare with earlier runs.
5. Check whether the differences are real with the paired bootstrap before you conclude anything.
6. Write a dated entry in the experiment README's "Run log", and update Results/Discussion if the picture changed.
7. Update this file: the status-board row, any new entries under "Findings waiting to be acted on" and "Gotchas".
8. Commit the results together with the README and tracker updates.
