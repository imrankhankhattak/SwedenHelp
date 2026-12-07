# 01: Docker and the local stack

## What we built
| File | Purpose |
|---|---|
| `rag/db.py` | Query-time DB layer: `psycopg` if `DATABASE_URL` is set, Supabase otherwise |
| `rag/retrieve.py` | Now calls `db.hybrid_search(...)` instead of the Supabase RPC directly |
| `Dockerfile` | Multi-stage build; runs as a non-root user; has a healthcheck |
| `.dockerignore` | Keeps `.env`, `.venv`, `.git` and tests out of the image |
| `docker-compose.yml` | `db` (pgvector/pg17) + `app`, with a healthcheck-gated start |
| `docker/initdb/00-roles.sql` | Creates `service_role` so the Supabase-flavoured `schema.sql` runs on plain Postgres |
| `scripts/seed_local.sh` | `pg_dump` of pages and chunks from Supabase into local Postgres, using a throwaway container |

## Process
1. Install Docker Desktop or OrbStack. Check it with `docker --version` and `docker compose version`.
2. `docker compose up -d db`. On first boot the database runs every file in `/docker-entrypoint-initdb.d/` in alphabetical order (roles, then schema).
3. Add `SUPABASE_DB_URL` to `.env`. In Supabase, go to Connect → **Session pooler** string.
4. `./scripts/seed_local.sh` copies about 1.5k pages and about 9.7k chunks.
5. `docker compose up --build app`, then open http://localhost:7860.
6. Check parity: ask the same question in the local app and the Render app. The top sources should be identical, because it's the same data, the same SQL and the same models.
7. Linux CLI practice (do these yourself, this is the "hands-on" evidence):
   - `docker compose ps`, `docker compose logs -f app`, `docker compose exec db psql -U postgres -d swedenhelp`
   - inside psql: `\dt`, `\df hybrid_search`, `explain analyze select ... order by embedding <=> ... limit 20;`
   - `docker image ls`, `docker history <image>` (why are some layers big?), `docker stats`

## Decisions

### D1.1: The DB layer switches on an env var, not a config flag in code
- **Why:** follows the twelve-factor "config in the environment" rule. The same image runs locally, in CI and in production, with only the env changed.
- **Trade-off:** nothing stops you running local code against production by mistake. Mitigation: `.env.example` documents both values clearly.

### D1.2: Multi-stage Dockerfile on `python:3.12-slim`
- **Options:** `python:3.12` (about 1 GB, has compilers), `slim` (about 150 MB), `alpine` (small, but musl libc breaks many wheels and forces slow source builds).
- **Choice:** `slim` with two stages. The build stage creates a venv; the runtime stage copies only the venv and the source.
- **Payoff:** a smaller image, a smaller attack surface, and faster pulls on deploy.

### D1.3: Run as a non-root user
- If the app is compromised, the attacker doesn't get root inside the container. Many Kubernetes and enterprise platforms refuse root containers by default.

### D1.4: `requirements-app.txt` in the image, not `requirements.txt`
- The image is the **online** path only (no torch or sentence-transformers). Ingestion stays offline. It's the same "heavy offline, light online" split that made Render's 512 MB work (see PROJECT_WRITEUP learnings).

### D1.5: Copy the dependency file before the source code
- Docker caches each layer. Because `requirements-app.txt` is copied and installed **before** the code, an edit to `app.py` reuses the cached dependency layer, so rebuilds take seconds instead of minutes.

### D1.6: Seed by `pg_dump`, not by re-ingesting
- Re-ingesting means a 1-hour crawl, loading bge-m3 locally, and load on government servers. `pg_dump --data-only` of 2 tables takes seconds, and its output is identical to production, which you need for a fair parity check.
- `page_versions` is skipped because the app's query path doesn't need history.
- Running `pg_dump` in a `postgres:17` container avoids installing it on the Mac. The client version has to be greater than or equal to the server's.

### D1.7: `depends_on` with `condition: service_healthy`
- Plain `depends_on` only waits for the container to **start**, not for Postgres to **accept connections**. The healthcheck uses `pg_isready`.

## Concepts
- **Image vs container:** the image is the read-only blueprint, built in layers. A container is a running instance of it with a thin writable layer on top.
- **Volume:** storage that outlives the container (`pgdata`). `docker compose down` keeps it; `down -v` deletes it, and with it your seeded data.
- **Compose networking:** services reach each other by **service name** (`db:5432`) on the compose network. From the Mac it's `localhost:5432`, because of `ports:`.
- **Init scripts:** `/docker-entrypoint-initdb.d/*.sql` run **only when the data directory is empty**. Changing `schema.sql` later has no effect unless you run `down -v` or apply a migration.
- **pgvector indexes:** HNSW (graph-based, high recall, slower to build, uses more memory) vs IVFFlat (cluster-based, needs `lists` tuning, and works best when built after the data is loaded).
- **Generated columns:** `tsv` is `generated always ... stored`, so `pg_dump` leaves it out and Postgres recomputes it on insert.

### Three ways to reach the database (the `.env` variables)
| Variable | Points to | Protocol | Used by |
|---|---|---|---|
| `SUPABASE_URL` + `SUPABASE_KEY` | Supabase's **HTTP API** (PostgREST) in front of the production database | HTTPS + API key | Production app on Render, ingest |
| `SUPABASE_DB_URL` | The **same** production database, reached directly | Postgres wire protocol, port 5432, user + password | Only `seed_local.sh` (`pg_dump` can't use a REST API) |
| `DATABASE_URL` | The **local** Postgres container | Postgres wire protocol | The app; set by compose to `db:5432`. Use `localhost:5432` when running on the host |

- **Session pooler vs direct connection:** Supabase's direct host is IPv6-only. The pooler (Supavisor) proxies over IPv4 for free, and Docker Desktop and most home networks are IPv4. With the pooler the username is `postgres.<project-ref>`, not just `postgres`, because that's how the pooler knows which project you mean.
- **`db` vs `localhost`:** containers find each other by service name on the compose network. The Mac reaches the database through the published port.

## Results
- Seed: **1,499 pages and 9,665 chunks** copied, matching production.
- Parity check: 4 questions, local Postgres vs Supabase, same Cloudflare models. Script: `search()` run once with each backend.

| Question | Same top 6? | Local | Supabase (from the Mac) |
|---|---|---|---|
| Apply for a work permit | identical | 0.65 s | 7.08 s (cold) |
| Swedish personal identity number | ranks 1–5 identical, #6 differs | 0.49 s | 2.76 s |
| Work while studying | identical | 0.56 s | 1.54 s |
| Best pizza in Stockholm (off-topic) | both 0 hits (no-answer path) | 0.76 s | 1.84 s |

- **Why #6 differs:** HNSW is an *approximate* nearest-neighbour index. Local Postgres built its graph in one pass after the bulk load; Supabase's graph grew one insert at a time. Different graphs can return slightly different top-40 dense candidates, so the reranker sees a slightly different pool. That's expected and harmless here, but it's why evals should measure **recall@k over a set**, not exact rank equality.
- **Latency caveat:** this is n=1 per question and includes a cold first call. The local number has no network hop to the database; the Supabase number includes PostgREST over the internet. Proper p50/p95 numbers come from the Phase 2 harness.

## What failed / gotchas
1. **`service_role` doesn't exist on plain Postgres.** `schema.sql` grants to a Supabase-only role. Fix: create it in `docker/initdb/00-roles.sql`, which runs before the schema because init scripts run in alphabetical order.
2. **A password with special characters broke the URL.** Error: `could not translate host name "#"@aws-1-…pooler.supabase.com"`. The password contained `@` and `#` and was wrapped in quotes. In a URL, `@` ends the user-info part and `#` starts a fragment, so the parser split the URL in the wrong place, and the quotes became part of the password. Fix: no quotes, and percent-encode the password (`urllib.parse.quote(pw, safe='')`, giving `@`→`%40`, `#`→`%23`). The script now also strips surrounding quotes.
3. **`password authentication failed for user "postgres"`.** Once the URL parsed, the password itself was wrong: a different secret had been pasted. Fix: reset the database password in Supabase to letters and numbers only. Safe to do, because the app uses the API key, not the database password.
4. **`docker: command not found` after installing Docker Desktop.** The CLI lives in `/Applications/Docker.app/Contents/Resources/bin`, and an already-open shell doesn't pick up the new PATH. Fix: open a new terminal or add that folder to the PATH in `~/.zshrc`.
5. **`ModuleNotFoundError: No module named 'rag'`** when running a script from another folder. Python adds the *script's* folder to `sys.path`, not the current folder. Fix: `PYTHONPATH=.` (in the container, `WORKDIR /app` plus `PYTHONPATH=/app`).

## Further learning
- Docker docs: "Multi-stage builds", "Build cache", "Compose file reference: healthcheck / depends_on".
- *The Twelve-Factor App*, sections III (Config) and X (Dev/prod parity).
- pgvector README: HNSW parameters (`m`, `ef_construction`, `ef_search`) and the recall-speed trade-off.
- Linux basics to practise: `ps`, `top`, `df -h`, `du -sh`, `curl -v`, `ss -ltnp`/`lsof -i :7860`, file permissions (`chmod`, `chown`), env vars and `export`.
- Next step up: Kubernetes basics (Deployment, Service, ConfigMap, Secret). The `HEALTHCHECK` maps to liveness and readiness probes.

## Interview questions

<details><summary>Why containerise a RAG app that already runs on Render?</summary>
Reproducibility and parity. The same image runs on a laptop, in CI and on any host (Render, Cloud Run, Kubernetes, on-prem). That removes "works on my machine" problems, lets CI run evals against the exact production artifact, and avoids lock-in to Render's buildpacks.
</details>

<details><summary>Walk me through your Dockerfile. What would you optimise?</summary>
Two stages: build a venv in the first, copy only the venv and the code into a slim runtime. The dependency layer comes before the code so it stays cached. The container runs as a non-root user with a healthcheck. Next optimisations: pin dependency versions with a lock file for reproducible builds, use `--mount=type=cache` for pip, and scan the image (`docker scout`/Trivy).
</details>

<details><summary>What's the difference between CMD and ENTRYPOINT? Between COPY and ADD?</summary>
ENTRYPOINT is the fixed executable; CMD gives the default arguments, or the default command when there's no ENTRYPOINT, and is easy to override at `docker run`. COPY copies local files. ADD can also fetch URLs and unpack tarballs; prefer COPY because it's explicit.
</details>

<details><summary>Your app container starts before Postgres is ready and crashes. How do you fix it?</summary>
Add a healthcheck to the DB (`pg_isready`) and `depends_on: condition: service_healthy`. On top of that, retry connections in the app: in production the DB can restart while the app is running, so startup order alone isn't enough.
</details>

<details><summary>How do you handle secrets in Docker?</summary>
Never bake them into the image: no `COPY .env`, and no `ENV API_KEY=` in the Dockerfile, because image layers are inspectable. Exclude `.env` in `.dockerignore` and inject secrets at runtime (`env_file`, platform secret stores, or Docker/K8s secrets). For build-time secrets use BuildKit `--secret`.
</details>

<details><summary>Why keep pgvector in Postgres instead of a dedicated vector DB (Pinecone, Qdrant)?</summary>
At about 10k chunks, Postgres + HNSW is fast enough. It gives transactions, joins (chunks → pages for freshness dates), full-text search for the hybrid keyword leg, and one system to operate. A dedicated vector DB pays off at hundreds of millions of vectors, for heavy filtering at scale, or for multi-tenant isolation needs.
</details>

<details><summary>HNSW vs IVFFlat?</summary>
HNSW is a layered proximity graph: better recall and speed, and you can build it on an empty table, but it uses more memory and builds more slowly. IVFFlat partitions the vectors into `lists` clusters and searches `probes` of them. It builds fast and uses less memory, but needs representative data before you build it, and its recall depends on tuning.
</details>

<details><summary>How did you keep local and production behaviour identical?</summary>
Same SQL function (`hybrid_search`) and same schema file, with data copied by `pg_dump`. The embedding and reranking models are the same Cloudflare endpoints. Only the transport differs: psycopg vs PostgREST. I checked parity by comparing the top sources for the same questions.
</details>

<details><summary>Your local and production results differ slightly for one query. Is that a bug?</summary>
Not necessarily. HNSW is approximate, and two indexes built differently (bulk load vs incremental inserts) can return slightly different candidates. I checked that ranks 1–5 matched and only #6 changed. That's why I evaluate with set-based metrics like recall@k over a golden set instead of exact rank equality. If I needed exact results I'd raise `hnsw.ef_search`, or run an exact scan (no index) as the reference.
</details>

<details><summary>Why did a database password break your connection string, and how do you prevent it?</summary>
A URL has reserved characters: `@` separates credentials from the host, `#` starts a fragment, and `/`, `:` and `?` are delimiters. A raw `@` in the password makes the parser read part of the password as the host. Either percent-encode the password, or pass the parts separately (libpq keyword form or `PGPASSWORD`) so nothing needs encoding. Never wrap the value in quotes in a `.env` file unless the loader strips them.
</details>

<details><summary>Linux: the app container is up but you can't reach port 7860. How do you debug it?</summary>
`docker compose ps` (is it running and healthy?), `docker compose logs app` (did it crash or bind to 127.0.0.1?), then check the port mapping, then `docker compose exec app python -c "urllib...localhost:7860"` from inside the container. On the host, `lsof -i :7860` shows a port conflict. The usual cause is a server bound to `localhost` instead of `0.0.0.0`; this app binds `0.0.0.0`.
</details>
