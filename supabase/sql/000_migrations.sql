-- PURPOSE: Supabase schema or function 000 migrations for honeycomb.
-- CELL SUPABASE — the migration record. One row per file in supabase/sql/.
--
-- Project: cgahfflzotplqsanetbb (Chronos)
-- Run this file first. Every other file gets a row here when it is applied.
--
-- Why: eight SQL files with no record is how a schema drifts. A fresh
-- database cannot say what it has, and a gate quietly stops working. After
-- this table exists, `scripts/supabase_migrate.py check` answers that
-- question with a number.
--
-- A file is applied once. The row holds the sha256 of the exact bytes that
-- were applied. If the file changes after that, `check` exits 1 and the file
-- is never re-applied behind your back.

create table if not exists public.schema_migrations (
  name       text primary key,
  sha256     text not null check (sha256 ~ '^[0-9a-f]{64}$'),
  applied_at timestamptz not null default now(),
  applied_by text not null default 'unknown'
);

comment on table public.schema_migrations is
  'One row per applied file. sha256 is of the bytes that were applied, not of the bytes on disk today. A mismatch is a finding, never a re-apply.';

create index if not exists idx_schema_migrations_time
  on public.schema_migrations (applied_at desc);

-- The record is readable by a person and writable only by the tool.
alter table public.schema_migrations enable row level security;

revoke all on public.schema_migrations from anon, authenticated;

-- No policy on purpose. The service role and the tool reach it. A client
-- cannot rewrite the history of what was applied.
