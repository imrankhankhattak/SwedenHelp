# 00: Roadmap and project-level decisions

## Goal
Show that you can **ship and measure** an AI system, not only build one. By the end of this project you'll have:
- the whole stack running locally with one command (Docker);
- an automated eval that scores retrieval and answers with numbers;
- traces of every request with latency and cost;
- a CI gate that blocks a pull request when quality drops.

Target CV line, filled only with real numbers: *"Dockerized RAG with CI regression evals: faithfulness X%, p95 latency Y s, $Z per 1K queries."*

## Architecture: before and after
```mermaid
flowchart LR
  subgraph Before
    U1[User] --> R[Render: Gradio app] --> SB[(Supabase pgvector)]
    R --> CF[Cloudflare: embed + rerank]
    R --> G[Groq / Gemini LLM]
  end
  subgraph After
    U2[User] --> A[app container]
    A --> PG[(postgres + pgvector container)]
    A --> CF2[Cloudflare]
    A --> G2[Groq / Gemini]
    A -. spans .-> LF[Langfuse]
    E[eval/run.py] --> A
    GH[GitHub Actions] --> E
  end
```

## Project-level decisions

### D0.1: Use the same SQL function for local and production
- **Context:** the app used the Supabase Python client (PostgREST over HTTP), which plain Postgres can't serve.
- **Options:** (a) run the full Supabase stack locally (about 10 containers); (b) add a small DB layer: `psycopg` when `DATABASE_URL` is set, Supabase otherwise; (c) switch production to plain Postgres too.
- **Choice:** (b). The retrieval logic already lives in one SQL function, `hybrid_search()`, so both backends just call it.
- **Trade-off:** there are two code paths to keep in step. The risk is small because the function has a single SQL definition (`db/schema.sql`).

### D0.2: Langfuse self-hosted via a compose profile; Langfuse Cloud by default
- **Context:** self-hosted Langfuse v3 needs Postgres, ClickHouse, Redis, MinIO, a web container and a worker, roughly 4–6 GB RAM, on a 16 GB laptop.
- **Choice:** `docker compose --profile tracing up` starts the self-hosted stack when you want it. Day-to-day development uses the Langfuse Cloud free tier. The code doesn't change, only `LANGFUSE_HOST`.
- **Trade-off:** traces sent to the cloud leave your machine. That's fine here because the data is public government pages and user questions, with no PII stored.

### D0.3: CI evals run against production Supabase with read-only secrets
- **Options:** (a) production DB through repo secrets; (b) a small fixture DB with mock models in CI.
- **Choice:** (a). It's realistic and catches real regressions.
- **Trade-off:** results depend on network conditions and free-tier rate limits, and secrets live in GitHub. Mitigations: use a read-only DB role and only run on PRs from the same repo, never from forks.

### D0.4: Eval size: 20 questions per PR, the full set nightly or on demand
- **Why:** the LLM judge runs on Groq's free tier, which is rate-limited, and a PR check should finish in a few minutes.
- **Trade-off:** 20 questions is a small sample, so a gate needs a tolerance band (for example "fail if faithfulness falls more than 5 points below baseline"). It shouldn't be an exact match. Phase 4 covers why.

## Timeline
Week 1: Docker. Week 2: golden set and eval harness. Weeks 2–3: tracing. Week 3: CI gate and README.
