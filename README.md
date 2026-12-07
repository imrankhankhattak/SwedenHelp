# SwedenHelp 🇸🇪

RAG assistant answering questions about life in Sweden from official sources, with citations.

**Stack:** Supabase (pgvector + hybrid search) · BAAI/bge-m3 embeddings (local for ingest, Cloudflare Workers AI for queries) · Groq / Gemini for answers · Gradio UI · hosted on Render free tier.

## Run locally
```bash
pip install -r requirements.txt
cp .env.example .env   # fill in keys
python app.py
```

## Deploy (Render)
`render.yaml` is a Render Blueprint: New → Blueprint → pick this repo, then set the secrets
`SUPABASE_URL`, `SUPABASE_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`, `CF_ACCOUNT_ID`, `CF_API_TOKEN`.
The hosted app installs only `requirements-app.txt` (no torch).

## Study notes
Production-edition learning log (process, decisions, interview Q&A): [docs/learning/](docs/learning/README.md)
