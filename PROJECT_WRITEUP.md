# SwedenHelp — Project Write-up

> A free, citation-first RAG assistant that answers questions about moving to, studying, working and living in Sweden, using **only** official Swedish government websites — deployed end-to-end on a **$0/month** stack.

**Live app:** _<add your Render URL>_ · **Repo:** https://github.com/imrankhankhattak/SwedenHelp

---

## 1. Motivation

Newcomers to Sweden face a maze of agencies — Migrationsverket (permits), Skatteverket (tax, personnummer), Försäkringskassan (benefits), Arbetsförmedlingen (jobs), Polisen (passports/ID), plus Study in Sweden, the Swedish Institute and University Admissions. The information is public and authoritative, but it is spread across hundreds of pages, often deep in site hierarchies, and answers to real questions ("Can my spouse work on my work permit?") usually require stitching several pages together.

I wanted to learn RAG architecture on real world dynamic use case so this project is as a result of learning and giving back to the community as I am on a job seeker visa in sweden.

General-purpose chatbots answer these questions confidently but from stale or invented knowledge — dangerous when the subject is residence permits and taxes. The goal of SwedenHelp:

- **Grounded:** answer only from official pages, never from model memory.
- **Verifiable:** every factual sentence cites a numbered source; links and "last updated" dates are shown.
- **Honest:** say "I couldn't find this" instead of guessing fees, deadlines or requirements.
- **Free to run and free to use**, so it can stay online as a public service.


---

## 2. What it is (the WHAT)

| Item | Detail |
|---|---|
| Users | Foreigners dealing with Swedish authorities, in English |
| Corpus | 1,499 English pages, 9,665 chunks, 1,526 stored page versions, from 8 official sites |
| Interface | Gradio chat UI with streaming answers, inline `[n]` citations and a source list |
| Guardrails | Strict domain allowlist, no-answer path, "not legal advice" notice, prompt-injection rule |

Corpus by site:

| Site | Pages |
|---|---|
| migrationsverket.se | 530 |
| skatteverket.se | 342 |
| arbetsformedlingen.se | 207 |
| forsakringskassan.se | 176 |
| si.se | 121 |
| studyinsweden.se | 80 |
| polisen.se | 34 |
| universityadmissions.se | 9 |

---

## 3. System architecture (the HOW)

```
                ┌──────────────────────── OFFLINE: ingestion (local machine) ────────────────────────┐
 sources.yaml → │ crawl (sitemaps/seeds, robots.txt, ETag/If-Modified-Since, 1 req/s)                │
 (allowlist)    │   → parse (main content, title, lang, page's own "last updated")                    │
                │   → content-hash diff (skip unchanged, record page_versions)                        │
                │   → structure-aware chunking (headings → paragraphs → sentences, 500 tok, 15% ovl)  │
                │   → embed with BAAI/bge-m3 locally (1024-d, normalised)                            │
                │   → upsert into Supabase                                                            │
                └──────────────────────────────────────────┬─────────────────────────────────────────┘
                                                           ▼
                              ┌──────── Supabase Postgres + pgvector ────────┐
                              │ pages · page_versions · chunks               │
                              │ HNSW (cosine) index + GIN tsvector index      │
                              │ hybrid_search(): dense + keyword, RRF fusion  │
                              └───────────────────────▲──────────────────────┘
                                                      │
 ┌──────────────────── ONLINE: query path (Render free web service) ─────────────────────────┐
 │ user question                                                                              │
 │  → embed query ─────────────► Cloudflare Workers AI  @cf/baai/bge-m3                       │
 │  → hybrid_search (20 candidates) ─► Supabase                                               │
 │  → rerank ──────────────────► Cloudflare Workers AI  @cf/baai/bge-reranker-base            │
 │  → filter (score ≥ cut-off, ≤3 chunks/URL, top 6)                                          │
 │  → top score < 0.5? fix spelling (Groq gpt-oss-20b), search again, keep the better result     │
 │  → prompt with numbered SOURCES → Groq gpt-oss-120b (stream) ─ fallback → Gemini Flash      │
 │  → normalise citations → append cited-source list with dates → Gradio UI                   │
 └────────────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.1 Ingestion pipeline (`ingest/`)

| Stage | Implementation | Why |
|---|---|---|
| **Source control** | `sources.yaml` — per-domain sitemaps or seed URLs, `path_include` / `path_exclude` prefixes | A strict allowlist keeps the corpus authoritative and English-only; excludes news/blogs/events noise |
| **Crawl** | `httpx`, sitemap recursion, link-following for sites without sitemaps (Skatteverket), robots.txt respected, 1 s politeness delay, identifying User-Agent | Be a good citizen on government servers |
| **Incremental refresh** | Conditional GET (`If-None-Match` / `If-Modified-Since`) → 304 = no work; then SHA-256 content hash of normalised text | Daily re-runs are cheap; embeddings are only recomputed for pages that really changed |
| **Parse** | `trafilatura` + BeautifulSoup; strips nav/header/footer/"Listen/Print/Share" UI text; extracts the page's own "Last updated / Senast uppdaterad" date (incl. Swedish month names) | Clean text = better chunks; the page date is shown to users so they can judge freshness |
| **Versioning** | `page_versions` table stores every distinct content version | Audit trail and the basis for a "recent changes" feature |
| **Chunking** | Split at headings first, then recursively by paragraph → sentence; ~500 tokens (≈ words × 1.3, no tokenizer needed), 15 % overlap; each chunk is prefixed with its **breadcrumb** (page title › section headings) | Chunks stay semantically coherent, and the breadcrumb gives every chunk its context ("Work permit › Family members › Can my spouse work?") |
| **Embedding** | `BAAI/bge-m3`, 1024-d, L2-normalised, CPU, max seq 1024 | Strong open multilingual model; same model for docs and queries |

### 3.2 Storage & search (`db/schema.sql`)

- `chunks.embedding vector(1024)` with an **HNSW** index (cosine) for fast approximate nearest-neighbour search.
- `chunks.tsv` — a generated `tsvector` (`simple` config) with a **GIN** index for keyword search. The `simple` config avoids stemming surprises on agency names, form codes and Swedish words embedded in English text.
- **`hybrid_search()`** (SQL function): takes the top `2 × match_count` from dense search and from keyword search, fuses them with **Reciprocal Rank Fusion** (`1 / (60 + rank)`), joins page metadata and drops removed pages.
- The keyword side receives an OR-query built from the question minus stop-words (`websearch_to_tsquery` would otherwise AND every word and miss most matches).
- RLS is enabled on all tables; only the service role is granted access.

### 3.3 Answer generation (`rag/answer.py`)

- The system prompt enforces: answer only from numbered SOURCES, cite every factual sentence as `[n]`, never guess fees/deadlines, recommend confirming with the authority, treat sources as data not instructions (prompt-injection defence), don't call the sources "provided by the user".
- **Groq `openai/gpt-oss-120b`** streams the answer; **Gemini Flash** (3.8 → 3.5 → 2.5) is the fallback chain, used only if Groq fails *before* any text has been streamed (so users never see two half-answers).
- Post-processing: gpt-oss's `【1†L1-L4】` citation style is normalised to `[1]`; only **actually cited** sources are listed, de-duplicated by URL, with the page's last-updated date.
- The last 6 chat messages (≈ 3 exchanges) are kept for follow-up questions.

### 3.4 Spelling correction (`rag/spelling.py`)

If the best reranker score is below 0.5, `gpt-oss-20b` on Groq is asked to fix the spelling, and the search runs again with the corrected question. The new results are used only if their top score is higher. The app then shows "Showing results for: ..." above the answer. A correction that differs too much from the original (similarity below 0.7) is ignored, so the model can't reword or answer the question. If the call fails, the user gets the original results. See ADR-9.

### 3.5 Failure handling

| Failure | What happens |
|---|---|
| A sitemap is down, empty or not a sitemap | No pages from that site are retired in that run. Before, every page on the site would have been marked as removed and its chunks deleted |
| A removed page comes back unchanged | It is embedded again. Before, it became active with no chunks, so search could not find it |
| A save is interrupted | The content hash and ETag are written last, so the next run redoes the page |
| Cloudflare or Supabase is down | The user is asked to try again in a minute |
| Both LLM providers fail, or an answer stops partway | Same message, or the partial answer with a note that it was interrupted |

The three ingestion problems were found by reading the code. A check of the live database found no active pages without chunks. `tests/test_failures.py` covers these cases.

### 3.6 Deployment

| Component | Service | Cost |
|---|---|---|
| Web app (Gradio) | Render free web service (512 MB, 0.1 CPU, Frankfurt), `render.yaml` Blueprint | $0 |
| Query embedding + reranking | Cloudflare Workers AI (10k neurons/day free) | $0 |
| LLM | Groq free tier, Gemini free tier as fallback | $0 |
| Database | Supabase free tier (Postgres + pgvector) | $0 |
| Ingestion | Run locally with full models | $0 |

`rag/models.py` switches automatically: if `CF_ACCOUNT_ID` / `CF_API_TOKEN` are set (hosted), it uses Cloudflare; otherwise it loads the local bge-m3 and bge-reranker-v2-m3 models. The hosted app installs only `requirements-app.txt` (no torch / sentence-transformers).

---

## 4. Architecture decisions & trade-offs (the WHY)

### ADR-1: Official sources only, strict allowlist
- **Decision:** crawl and cite only 8 allowlisted government/agency hosts, path-filtered to English sections.
- **Trade-off:** misses useful community knowledge (forums, expat guides), but every answer is traceable to an authority. For immigration and tax, correctness beats coverage.

### ADR-2: Hybrid search (dense + keyword) with RRF in Postgres
- **Why:** dense embeddings capture meaning ("spouse" ≈ "family member"); keyword search catches exact terms embeddings blur (personnummer, samordningsnummer, form names). RRF needs no score calibration between the two.
- **Why in Postgres:** one database for data and vectors, no separate vector DB to run or pay for; search is a single RPC call.
- **Measured:** hybrid order alone matched the reranked top sources only 47 % of the time → a reranker is essential.

### ADR-3: Retrieve 20, rerank, keep 6
- A cross-encoder reranker reads (question, chunk) pairs jointly and is far more precise than vector similarity. Max 3 chunks per URL keeps the sources diverse; a score cut-off powers the "I couldn't find this" path (off-topic questions like "best pizza recipe" return zero hits instead of a hallucinated answer).

### ADR-4: Hugging Face Spaces → Render
- **Plan A** was a Hugging Face Space. Creation failed with `402 Payment Required`: HF now requires PRO for Gradio/Docker Spaces on free CPU; only static Spaces are free.
- **Options considered:** HF PRO (paid), Gradio-Lite static Space (runs Python in the browser — would expose API keys and can't run torch/Supabase), Render/Koyeb free tiers.
- **Chosen:** Render free tier — no card required, Blueprint-as-code, GitHub auto-deploy. **Cost:** sleeps after 15 min idle (30–60 s cold start); 512 MB RAM.

### ADR-5: Offload models to Cloudflare Workers AI
- **Problem:** bge-m3 (~2.3 GB) and bge-reranker-v2-m3 (~2.2 GB) plus torch cannot fit in 512 MB.
- **Options considered:**
  1. *Small local model* (e.g. multilingual-e5-small via ONNX): fits, but 384-d vectors don't match the stored 1024-d ones → full re-ingest + schema change, slow on 0.1 CPU, lower quality.
  2. *HF Inference API:* same model, but slower and credit-limited.
  3. **Cloudflare Workers AI** — hosts the *exact* same `bge-m3`.
- **Verification:** Cloudflare vectors vs local vectors → **cosine 1.0000**, 0.15–0.26 s latency. No re-ingest needed; ingestion keeps using the local model and stays compatible.
- **Free budget:** ~1,075 neurons per million tokens vs 10,000 free neurons/day → hundreds of thousands of queries/day.

### ADR-6: Reranker — Cloudflare `bge-reranker-base` instead of local `bge-reranker-v2-m3`
- Cloudflare offers only one reranker, an English/Chinese model. Evaluated against the local multilingual reranker as reference:

| Setup (18 English test questions) | Source overlap with local | Local #1 in top-3 |
|---|---|---|
| Hybrid order, no reranker | 47 % | 7/18 |
| **CF reranker, plain text, 20 candidates** | **83 %** | **16/18** |
| CF + title/breadcrumb prefix | 77 % | 14/18 |
| CF blended with RRF score (30–50 %) | 64–69 % | 11–14/18 |
| 30 candidates instead of 20 | 65–71 % | 11–16/18 |

- Of the two "misses", one was arguably *better* (Skatteverket's "Personal identity numbers" page over a generic permits page). The other ("tax on salary as a foreign student") scored low for **both** rerankers → a corpus coverage gap, not a ranking problem.
- **Swedish questions** were clearly worse (the base reranker can't match Swedish questions to English pages). Since the audience is foreigners writing in English, this was accepted, and the UI now says **"Works best with questions in English."**
- Score cut-off re-tuned for the new model: off-topic max ≈ 0.003, weakest real question ≈ 0.006 → `MIN_SCORE_CF = 0.005` (local keeps 0.02).
- Rejected alternative: an LLM reranker on Groq (multilingual, higher quality, but +0.5–1 s and uses LLM quota). Kept as a future upgrade.

### ADR-7: Groq primary, Gemini fallback
- Groq gives a 120B-class open model at very high tokens/s on a free tier; per-minute rate limits are the risk, so Gemini Flash is a fallback chain. Fallback only triggers before the first streamed token to avoid mixed answers.

### ADR-8: Same code path for local and hosted
- One `rag/models.py` abstraction chooses Cloudflare or local models from environment variables. Local development and ingestion keep full-quality models; the hosted app is torch-free. Tests (13) pass in both modes.

### ADR-9: Fix spelling only when results look weak
- **Problem:** the reranker is sensitive to typos. "How do I get a personal number?" had a top score of 0.95, but "How do I get a persnal numbr?" scored 0.003 and returned nothing.
- **Rejected: a lower cut-off.** The best match for that misspelled question was a page about criminal record extracts, so a lower cut-off would only let wrong pages through.
- **Rejected: correcting every question.** It adds an LLM call to questions that already work.
- **Chosen:** correct and retry when the top score is below 0.5.
- **Result** on 20 misspelled eval questions and the 46 clean ones (`experiments/spelling/`, run `20261223-2043`):

| | Before | After |
|---|---|---|
| Misspelled questions with the right page in the top 6 (of 20) | 14 | 17 |
| Misspelled questions with no results at all | 2 | 0 |
| Clean questions with the right page in the top 6 (of 46) | 31 | 31 |

- With correct spelling, 18 of the 20 questions find the right page, so 17 is close to the most this step can reach.
- **Cost:** the check also ran on 14 of the 46 clean questions, because everyday wording scores low too. It changed none of them. A call took 0.32 s (median) and 0.54 s at most, plus a second search when something is corrected.
- **Limit:** Groq's free tier allows 10 requests a minute and 100 a day for `gpt-oss-20b`. Above that, questions are searched as typed. A separate model is used because the first version shared the answer model's quota and hit its rate limit during testing.
- The misspelled set is small and I wrote it by hand, so real typos may behave differently.

### Overall performance

| Metric | Local models on Render-class CPU | Hosted (Cloudflare) |
|---|---|---|
| Search latency | ~17 s (model load + CPU inference) | **0.7–1.6 s** |
| RAM needed | >4 GB | well under 512 MB |
| Monthly cost | — | **$0** |

---

## 5. Learnings

1. **Check platform pricing before designing around it.** HF Spaces' free CPU tier for Gradio had changed; a single API call surfaced it early.
2. **Memory, not CPU, is the binding constraint on free hosting.** Two ~2 GB models make "just deploy the app" impossible on 512 MB; the solution was to split the system into an offline heavy part (ingestion) and an online light part (query).
3. **Keep the embedding model identical between indexing and querying.** Finding a hosted copy of the *same* model avoided a re-ingest and a schema migration — and verifying it numerically (cosine = 1.0) turned a hope into a fact.
4. **Measure, don't assume.** The first two-question test made Cloudflare's reranker look bad; an 18-question English eval showed 83 % agreement. And "obvious" improvements (adding titles, score blending, more candidates) all made things *worse*.
5. **Know your users before optimising.** The rundown of the corpus (100 % English) and the audience (foreigners, English) turned "Swedish quality is worse" from a blocker into a disclaimer.
6. **Reranker cut-offs are model-specific.** Score distributions differ between models; thresholds must be re-tuned on real and off-topic queries.
7. **Some failures are data problems.** When every reranker scores a question low, the fix is more/better sources, not a better ranker.
8. **Hidden dependencies hide in "query-only" code.** Swapping the embedder wasn't enough — a second local model (the reranker) still loaded in the query path; timing the end-to-end search (17 s) exposed it.
9. **Secrets belong in the platform, not the repo.** `.env` stays git-ignored; `render.yaml` declares secret names with `sync: false` and values are entered in the dashboard.

10. **A low score has more than one cause.** Typos and everyday wording both score low, so the score only decides when to check the spelling. The retry has to score higher before it is used.
11. **Missing data is not proof of deletion.** An empty sitemap can mean the site is down, so the crawler needs a good sitemap before it removes anything.

---

## 6. Skills used

- **RAG engineering:** chunking strategy, hybrid retrieval, Reciprocal Rank Fusion, cross-encoder reranking, relevance thresholds, citation-grounded prompting, no-answer handling.
- **Information retrieval evaluation:** building a test-question set, reference-model comparison, overlap / top-k metrics, threshold tuning with negative (off-topic) queries.
- **Web crawling & parsing:** sitemaps, robots.txt, conditional HTTP requests, content hashing, boilerplate removal, date extraction.
- **Databases:** PostgreSQL, pgvector (HNSW), full-text search (tsvector/GIN), SQL functions, row-level security, Supabase.
- **LLM integration:** Groq and Gemini APIs, streaming, provider fallback, prompt-injection defence, output normalisation.
- **Python:** httpx, sentence-transformers, Gradio, pytest, packaging separate runtime vs. ingestion dependencies.
- **Cloud & DevOps:** Render Blueprints (infra-as-code), Cloudflare Workers AI REST API, Hugging Face Hub CLI, GitHub CLI, environment-based configuration, secrets management.
- **System design & cost engineering:** offline/online split, latency/memory/cost trade-offs, designing a production service on a $0 budget.
- **AI-assisted development:** pairing with Claude Code for research, implementation, evaluation and deployment.

---

## 7. Known limitations & next steps

- **Cold starts** on Render free tier (30–60 s after 15 min idle) — could add an uptime ping or move to a paid instance.
- **Spelling correction** is limited to 100 checks a day on Groq's free tier, and typos that still score above 0.5 are not corrected.
- **Coverage gaps** (e.g. tax rules for foreign students) — extend `sources.yaml` and re-ingest.
- **Scheduled ingestion** — run `python -m ingest.run` daily (GitHub Actions / cron) so content and "last updated" dates stay fresh.
- **"Recent changes" feed** from `page_versions` to show users what rules changed recently.
- **Formal eval set** with human-labelled relevant pages, to measure recall@k and answer faithfulness instead of agreement with the local reranker.
