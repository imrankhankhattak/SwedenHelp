#!/usr/bin/env bash
# Copy pages + chunks from Supabase into the local Docker Postgres (one-off, ~10k rows).
# Needs SUPABASE_DB_URL in .env. Uses a postgres:17 container for pg_dump, so nothing to install.
set -euo pipefail
cd "$(dirname "$0")/.."
SUPABASE_DB_URL=$(grep -E '^SUPABASE_DB_URL=' .env | tail -1 | cut -d= -f2- | sed -E 's/^["'"'"']//; s/["'"'"']$//')
: "${SUPABASE_DB_URL:?set SUPABASE_DB_URL in .env}"

for t in pages chunks; do   # parents before children (FK)
  echo "copying $t ..."
  docker run --rm postgres:17 pg_dump "$SUPABASE_DB_URL" --data-only --no-owner --table="public.$t" \
    | docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres -d swedenhelp
done
docker compose exec -T db psql -U postgres -d swedenhelp -c \
  "select (select count(*) from pages) pages, (select count(*) from chunks) chunks;"
