# Spelling: does correct-and-retry help?

**Question:** when a search looks weak, does fixing the spelling and searching again find the right page, without disturbing questions that are spelled correctly?

**Setup:** live search (Supabase, Cloudflare bge-m3 and bge-reranker-base) and `openai/gpt-oss-20b` on Groq. The check runs when the top reranker score is below 0.5.
- `typos_en.jsonl`: 20 questions from `chunking/eval_en.jsonl`, misspelled by hand.
- Clean set: all 46 questions in `chunking/eval_en.jsonl`.

Run it from the repo root: `python -m experiments.spelling.run`. It takes one to two minutes because Groq allows 10 requests a minute, and uses about 18 of the 100 daily requests.

## Results (`20261223-2043`)
| | Before | After |
|---|---|---|
| Misspelled questions with the right page in the top 6 (of 20) | 14 | 17 |
| Misspelled questions with no results at all | 2 | 0 |
| Clean questions with the right page in the top 6 (of 46) | 31 | 31 |

With correct spelling, 18 of the 20 find the right page. The check ran on 14 of the 46 clean questions and changed none. Median call 0.32 s, max 0.54 s.

## Limits
- 20 hand-written questions is a small set. The change from 14 to 17 is 3 questions.
- "who is eligable for parentel benifit" scores 0.548, just above the trigger, so it is not corrected and misses the right page.
- The 0.5 trigger was picked by looking at these scores, not on a separate set. It has not been tested with the local reranker.

## Run log
- **2026-12-23, `20261223-2039`:** incomplete. 2 spelling calls hit the rate limit even after waiting.
- **2026-12-23, `20261223-2043`:** calls sent one at a time, no failures. Decision: use it in the app.
