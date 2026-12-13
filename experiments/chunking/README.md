# Experiment: chunking parameters vs retrieval quality

**Question.** Do production's chunking settings (structure-aware, 500 tokens, 15% overlap, breadcrumb prefix, `bge-m3`) find the right official page for a user's question? Would different settings find it more often, especially when the user's words differ from the page's (*"job seeker visa"* vs Migrationsverket's *"Look for work or start a business"*)?

**Scope.** Retrieval only, no LLM generation. English pages only (1,499 pages across 8 sites). The approach follows the retrieval-evaluation notebook in [SmallRAG](https://github.com/imrankhankhattak/SmallRAG): change one variable, keep everything else fixed, measure recall and MRR.

## Files
| File | What it is |
|---|---|
| `chunking_experiments.ipynb` | The experiment. It runs on Colab or Kaggle (T4 GPU), or locally with `run_local.py`. |
| `eval_en.jsonl` | Eval set: 46 questions with their relevant page URLs. Built by `scripts/build_eval.py`. |
| `run_local.py` | Runs the notebook's code cells locally, with no Jupyter needed. |
| `compare.py` | Prints one run, or one metric across all runs. |
| `results/runs.csv` | Append-only log with one row per (run, model, config, mode). This is the file for comparing runs. |
| `results/<RUN_ID>/` | Files for one run: `summary.csv`, `per_question.csv` (rank of the right page for every question), `mrr.png` and `meta.json`. |

Data, which is gitignored and lives in `data/`:
- `pages_en.jsonl` is created by `python -m scripts.export_pages`.
- `pages_md.jsonl` holds the re-fetched markdown.
- `emb_cache/` holds the embeddings.

## Method

### Data
The database only stores each page's *plain text*, with headings stripped (`page_versions.text`). Production chunks the *markdown*, which has `##` headings (`ingest/run.py`). So the notebook re-fetches every URL and runs a copy of `ingest/parse.py`'s `main_to_markdown` to get the headings back. It uses the same user agent, 1 request per second per site, and respects robots.txt. Without this step the structure-aware chunker would quietly turn into a paragraph splitter.

### Eval set (`eval_en.jsonl`)
46 questions written by hand from the raw pages. Each is tagged with the page URLs that answer it (1–3 URLs). There are two kinds:
- **easy (25):** the question uses the page's own vocabulary, e.g. *"How do I apply for a coordination number?"*
- **hard (21):** the question uses colloquial or foreign terms that **never appear on any page**, e.g. *job seeker visa, startup visa, post-study work visa, PR, naturalization, social security number, maternity leave, dole, freelancer, gap year, girlfriend*. These test the vocabulary gap that real users bring.

Every question's URL pattern is checked against the exported pages, so a question can never point at a page that doesn't exist.

### Metrics (page level)
Retrieved chunks are collapsed to distinct pages, keeping the best rank per page, and the top 10 pages are scored. Several chunks from the same page count once.
- **hit@k:** the share of questions where *any* relevant page is in the top k (k = 1, 5, 10).
- **MRR@10:** the mean of 1/rank of the first relevant page, scored 0 if none is in the top 10. This is the headline metric because it rewards putting the right page first.
- Every metric is reported overall and split by easy/hard.

### Retrieval modes
- **dense:** cosine similarity between the `bge-m3` query embedding and each chunk embedding.
- **hybrid:** dense combined with BM25 using Reciprocal Rank Fusion (k = 60). This mirrors production's `hybrid_search()` (pgvector + Postgres full-text search). BM25 here is not Postgres `ts_rank`, so hybrid numbers are close to production but not identical.
- No reranker. Production uses `bge-reranker-base` on top, so these numbers measure the candidate stage only.

### Configs (one variable changed at a time)
| Config | Changes from prod |
|---|---|
| `prod struct-500-15%` | Baseline: heading-aware split, 500 tokens, 15% overlap, breadcrumb, merge small sibling sections |
| `struct-250-15%` / `struct-800-15%` | Chunk size |
| `struct-500-0%` / `struct-500-30%` | Overlap |
| `struct-500-15% no-crumb` | No `Site > Title > H2 > H3` prefix |
| `struct-500-15% no-merge` | Don't merge small sections under the same H2 |
| `fixed-500-15%` | Naive word window over the plain text, ignoring structure |
| `fixed-500-15% +title` | Naive window with a `Site > Title` prefix |

Tokens are approximated as words × 1.3, as in production. Embeddings are cached per chunk text, so chunks that appear in several configs are embedded once.

### Known limitations
- 46 questions is small. One question is worth about 2 points of hit@k, so differences under about 5 points are noise.
- One author wrote the questions and labels after reading the pages, so the "easy" ones may be easier than real queries.
- The pages were re-fetched on the run date and may differ slightly from the text in the database.
- There's no reranker stage, as noted above.

## Results: run `20261207-0046-kaggle` (Tesla T4, eval `fc402577`)
Full numbers are in `results/20261207-0046-kaggle/` (`summary.csv`, `per_question.csv`, `mrr.png`). To reprint them, run `python experiments/chunking/compare.py`.

| Config (bge-m3) | Mode | hit@1 | hit@5 | hit@10 | MRR@10 | MRR easy | MRR hard | Chunks |
|---|---|---|---|---|---|---|---|---|
| **fixed-500-15% +title** | dense | **0.54** | **0.76** | **0.87** | **0.634** | **0.861** | **0.364** | 5,026 |
| fixed-500-15% | dense | 0.43 | 0.72 | 0.80 | 0.557 | 0.775 | 0.298 | 5,026 |
| struct-800-15% | dense | 0.41 | 0.72 | 0.83 | 0.549 | 0.772 | 0.283 | 8,606 |
| struct-500-0% | dense | 0.39 | 0.72 | 0.87 | 0.540 | 0.772 | 0.263 | 9,615 |
| struct-500-30% | dense | 0.37 | 0.74 | 0.85 | 0.528 | 0.752 | 0.261 | 9,761 |
| struct-250-15% | dense | 0.39 | 0.70 | 0.85 | 0.525 | 0.765 | 0.239 | 13,357 |
| prod struct-500-15% | dense | 0.35 | 0.72 | 0.87 | 0.517 | 0.752 | 0.236 | 9,665 |
| struct-500-15% no-merge | dense | 0.37 | 0.72 | 0.85 | 0.504 | 0.748 | 0.214 | 13,376 |
| struct-500-15% no-crumb | dense | 0.22 | 0.67 | 0.83 | 0.424 | 0.581 | 0.237 | 9,665 |
| prod struct-500-15% | **hybrid** | 0.30 | 0.54 | 0.65 | 0.417 | 0.628 | 0.165 | 9,665 |

Hybrid is worse than dense for every config. The best hybrid row is fixed+title at 0.538. All rows are in `runs.csv`.

**Is a difference real?** The table below compares two configs question by question (paired, dense mode). The 95% confidence interval comes from bootstrapping over the 46 questions. "Wins / losses" counts the questions where the first config ranked the right page higher or lower than the second.

| Comparison | ΔMRR | 95% CI | Wins / losses | Verdict |
|---|---|---|---|---|
| fixed+title vs prod | +0.117 | +0.039 … +0.201 | 17 / 8 | real |
| fixed+title vs fixed (title prefix) | +0.077 | +0.004 … +0.153 | 13 / 3 | real, small |
| prod vs no-crumb (breadcrumb) | +0.093 | −0.003 … +0.192 | 18 / 9 | likely |
| struct-800 vs prod (500) | +0.032 | −0.001 … +0.075 | 9 / 2 | likely, small |
| prod vs no-merge | +0.013 | −0.018 … +0.041 | 10 / 4 | noise |
| prod: dense vs hybrid | +0.100 | — | 19 / 6 | real |

## Discussion
1. **A plain word window with the page title beat production's heading-aware chunker:** MRR 0.634 vs 0.517. Almost all of the gain is at rank 1 (hit@1 0.54 vs 0.35). hit@10 is the same (0.87), so both find the page, but the fixed window ranks it first more often. *Hypothesis, not yet tested:* with headings, chunks are small (about 215 tokens on average, 9.7k chunks). A small section like "Prepare this before you apply" reads almost the same on dozens of Migrationsverket pages (apply/extend/employer variants of each permit). Larger windows carry more of the page that sets it apart. The size trend supports this: 250 < 500 < 800 tokens.
2. **Putting the page title into the chunk text is the cheapest win.** It helps both chunkers by about +0.08 to +0.09 MRR. Without the breadcrumb, hit@1 halves (0.35 → 0.22).
3. **Overlap (0/15/30%) and merging small sections made no measurable difference.** They aren't worth tuning.
4. **Hybrid search hurt in every config.** For prod it cost −0.10 MRR, and −0.07 on hard questions. BM25 has no way to match "dole" or "PR" to the page's wording, so fusion pulls in pages that merely share keywords. *Caveat:* production uses Postgres FTS (`simple` config) and then a reranker, so test this in the real pipeline before turning off the keyword half.
5. **Hard questions remain the weak spot** (best MRR 0.36 vs 0.86 for easy). Four hard questions have no relevant page in the top 10 for either the prod or the best config:
   - *job seeker visa* (top result: Seasonal workers)
   - *PR*
   - *tax ID for a few months*
   - *girlfriend joining on a work visa*

   The motivating example still fails. Chunking can't close a vocabulary gap. That needs the query side changed: an LLM query rewrite, HyDE (embedding a drafted answer instead of the question), or a small glossary (job seeker → look for work, PR → permanent residence permit, …).

## Next experiments
- [x] Sweep fixed-window+title sizes (300 / 500 / 800). Also try a structure chunker that merges across H2s up to about 500 tokens, so it keeps headings without tiny chunks. → E2, run `20261213-1523-colab`: size doesn't matter (300–1000 all within noise); merge-across-H2s matches fixed-500 +title.
- [ ] Add the reranker stage (`bge-reranker-v2-m3` over the top 50 chunks) so the numbers match production end to end. Re-check hybrid vs dense after reranking.
- [ ] Rewrite the query for hard questions (glossary first, then an LLM rewrite) and measure on the same eval set.
- [ ] Grow the eval set to about 100 questions to roughly halve the confidence intervals. Add ones taken from real user logs. A new set gets a new `eval_sha`, so it isn't compared with this run.

## Run log
<!-- Add a dated entry for every run: what changed, the headline numbers (copied from results/), and what you concluded. -->

### 2026-12-07: local attempt (stopped, no scores)
- Fetched markdown for all 1,499 pages (674 s). 1,289 of them have H2/H3 headings.
- With headings, the prod config gives **9,665 chunks**, about 215 tokens on average. The plain-text test produced 5,066. Most pages' sections are smaller than 500 tokens, so the chunk size cap rarely applies.
- Embedding on Apple's GPU (`mps`) took 1,077 s for this one config. The run was stopped so it could move to Kaggle. Its embeddings are reused there through `bge-m3.pkl`.

### 2026-12-07: run `20261207-0046-kaggle` (first full run)
- Kaggle Tesla T4, all 9 configs × dense/hybrid, eval `fc402577` (46 questions). Pages had markdown from the local fetch (1,499/1,499, 1,289 with headings).
- Headline: prod **0.517** MRR@10 (dense), **0.417** (hybrid). Best: `fixed-500-15% +title` dense at **0.634** (+0.117, CI +0.04 … +0.20).
- Conclusions: keep the title in the chunk text. Larger, page-context-rich chunks beat small heading sections. Hybrid hurts before reranking. Hard (colloquial) questions need query-side work. See Results and Discussion above.

### 2026-12-12: run `20261212-0915-colab` (Colab check, same setup)
- Colab Tesla T4, same 9 configs × dense/hybrid, same eval `fc402577`. Its purpose was to check that Colab gives the same numbers as Kaggle.
- 32,200 chunks were embedded fresh on Colab. Only `prod struct-500-15%` came from the cache. Embedding took about 8 minutes in total.
- All 36 metric values and all 828 top-1 pages are **identical** to `20261207-0046-kaggle`. The runs are reproducible across platforms, so Colab and Kaggle runs can be compared directly. No findings changed.

### 2026-12-13: run `20261213-1523-colab` (E2: size sweep + merge across H2s)
- Colab Tesla T4, eval `fc402577`. 9 configs: the E1 anchors (prod, fixed-500 +title; they reproduce E1 exactly: 0.517 / 0.634), fixed+title at 300/400/650/800/1000, and a new `merge="page"` structure chunker that merges sections across H2s up to `max_tokens` (sub-headings kept inline in bold, breadcrumb `Site > Title`).
- Dense MRR@10: fixed+title 300 **0.599**, 400 **0.616**, 500 **0.634**, 650 **0.607**, 800 **0.634**, 1000 **0.593**; merge-page 500 **0.622**, 800 **0.628**. Hard-question hit@5 is best for merge-page (0.62 vs 0.52 for fixed-500).
- Paired bootstrap (dense, 10k resamples) vs fixed-500 +title: every other size and both merge-page configs are within noise (Δ −0.042 … 0.000, all CIs cross 0). vs prod: merge-page-500 **+0.105** (CI +0.035 … +0.181, 16/6), merge-page-800 **+0.111** (CI +0.033 … +0.192), fixed-500 +title +0.117 (CI +0.037 … +0.200).
- Hybrid still loses to dense in every config.
- Conclusions: (1) chunk size between 300 and 1000 tokens doesn't matter here; the E1 "250 < 500 < 800" trend was about the *tiny* heading sections, not size. (2) The problem with prod was too many tiny sections (avg 214 tokens), not headings: merging across H2s recovers the whole gain while keeping the heading-aware chunker. (3) Recommended prod change: `merge="page"` at 500 tokens — the smallest code change to `ingest/chunk.py` (drop the same-H2 condition on merging), ~5.6k chunks vs 9.7k. Still confirm after reranking (E3).
