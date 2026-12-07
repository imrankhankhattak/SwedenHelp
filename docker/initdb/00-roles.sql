-- db/schema.sql grants to Supabase's service_role. Plain Postgres doesn't have it, so create it first.
do $$ begin
  if not exists (select from pg_roles where rolname = 'service_role') then
    create role service_role nologin;
  end if;
end $$;
