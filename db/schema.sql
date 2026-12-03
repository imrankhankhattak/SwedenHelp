-- SwedenHelp schema. Run once in Supabase SQL editor.
create extension if not exists vector;

-- One row per crawled official page.
create table if not exists pages (
  url            text primary key,
  domain         text not null,
  title          text,
  lang           text,                       -- 'en' | 'sv'
  last_updated   date,                       -- the page's own "Last updated / Senast uppdaterad"
  etag           text,
  http_last_mod  text,
  content_hash   text,                       -- sha256 of normalised text
  fetched_at     timestamptz not null default now(),
  changed_at     timestamptz,                -- when we last detected a content change
  status         text not null default 'active'  -- 'active' | 'removed'
);

-- History of every content version we have seen (powers "Recent changes").
create table if not exists page_versions (
  id            bigserial primary key,
  url           text not null references pages(url) on delete cascade,
  content_hash  text not null,
  text          text not null,
  diff_summary  text,
  captured_at   timestamptz not null default now()
);
create index if not exists page_versions_captured_idx on page_versions (captured_at desc);

-- Retrieval units.
create table if not exists chunks (
  id          bigserial primary key,
  url         text not null references pages(url) on delete cascade,
  chunk_index int  not null,
  breadcrumb  text not null,
  text        text not null,               -- breadcrumb + section text (what gets embedded)
  embedding   vector(1024) not null,       -- BAAI/bge-m3 dense, normalised
  tsv         tsvector generated always as (to_tsvector('simple', text)) stored,
  unique (url, chunk_index)
);
create index if not exists chunks_embedding_hnsw on chunks using hnsw (embedding vector_cosine_ops);
create index if not exists chunks_tsv_gin on chunks using gin (tsv);

-- Hybrid search: dense (cosine) + keyword (FTS), fused with Reciprocal Rank Fusion.
create or replace function hybrid_search(
  query_text      text,
  query_embedding vector(1024),
  match_count     int  default 20,
  rrf_k           int  default 60
)
returns table (
  id bigint, url text, breadcrumb text, text text,
  title text, domain text, last_updated date, fetched_at timestamptz,
  changed_at timestamptz, dense_sim float, score float
)
language sql stable as $$
  with dense as (
    select c.id, 1 - (c.embedding <=> query_embedding) as sim,
           row_number() over (order by c.embedding <=> query_embedding) as rnk
    from chunks c
    order by c.embedding <=> query_embedding
    limit match_count * 2
  ),
  kw as (
    select c.id,
           row_number() over (order by ts_rank_cd(c.tsv, q) desc) as rnk
    from chunks c, websearch_to_tsquery('simple', query_text) q
    where c.tsv @@ q
    order by ts_rank_cd(c.tsv, q) desc
    limit match_count * 2
  ),
  fused as (
    select coalesce(d.id, k.id) as id,
           d.sim,
           coalesce(1.0 / (rrf_k + d.rnk), 0) + coalesce(1.0 / (rrf_k + k.rnk), 0) as score
    from dense d full outer join kw k on d.id = k.id
  )
  select c.id, c.url, c.breadcrumb, c.text,
         p.title, p.domain, p.last_updated, p.fetched_at, p.changed_at,
         coalesce(f.sim, 1 - (c.embedding <=> query_embedding)) as dense_sim,
         f.score
  from fused f
  join chunks c on c.id = f.id
  join pages  p on p.url = c.url and p.status = 'active'
  order by f.score desc
  limit match_count;
$$;

-- ── API access ────────────────────────────────────────────────────────────
-- Newer Supabase projects don't auto-grant tables created in SQL to the API roles.
-- Only the server-side secret key (service_role) may touch these tables; RLS with
-- no policies keeps anon/authenticated keys locked out.
grant usage on schema public to service_role;
grant select, insert, update, delete on pages, page_versions, chunks to service_role;
grant usage, select on all sequences in schema public to service_role;
grant execute on function hybrid_search(text, vector, int, int) to service_role;

alter table pages         enable row level security;
alter table page_versions enable row level security;
alter table chunks        enable row level security;
