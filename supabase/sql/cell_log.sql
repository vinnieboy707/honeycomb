-- PURPOSE: Supabase schema or function cell log for honeycomb.
-- CELL LOGS — one table for every log line, error, lint, build, syntax and
-- test result, for every cell and every chain.
--
-- Project: cgahfflzotplqsanetbb (Chronos)
-- Safe to run twice: every statement is guarded.
--
-- Run supabase/sql/secrets.sql first. This file reuses its token table
-- (public.cell_secret_cells) and its hash function (public.cell_token_hash).
--
-- What this file does NOT contain: a secret value. A row holds text only, and
-- the client that builds a row redacts key-shaped text before the row exists.
--
-- Shape:
--   * one table, public.cell_log, append only
--   * one write door, cell_log_write(), gated by the cell's own token
--   * one read door, cell_log_read(), same gate, for the maintenance check
--   * row level security on, no table grant to anon or authenticated
--   * indexes on (source_cell, ts) and on (trace_id)

do $$
begin
  begin execute 'create extension if not exists pgcrypto with schema extensions'; exception when others then null; end;
end $$;

-- ---------------------------------------------------------------- table -----

create table if not exists public.cell_log (
  id            bigserial primary key,
  ts            timestamptz not null default now(),
  level         text not null default 'info'
                check (level in ('debug','info','warn','error','fatal')),
  kind          text not null default 'log'
                check (kind in ('log','error','lint','build','test','trade','secret','vote')),
  source_cell   text not null,
  chain         text not null default '' check (chain in ('','base','arb','sol')),
  trace_id      text not null,
  span_id       text not null default '',
  component     text not null default 'honeycomb',
  command       text not null default '',
  exit_code     integer,
  duration_ms   double precision,
  message       text not null,
  error_type    text not null default '',
  error_detail  text not null default '',
  file          text not null default '',
  line          integer,
  context       jsonb not null default '{}'::jsonb,
  rule_id       text not null default '',
  rule_version  text not null default '',
  repro         jsonb not null default '{}'::jsonb,
  commit_sha    text not null default '',
  artifact_hash text not null default ''
);

comment on table public.cell_log is
  'One row per log line, error, lint, build, syntax or test result. Append only. Never a secret value.';

comment on column public.cell_log.trace_id is
  'One id for one run. Every row from that run carries it. A failure with no trace cannot be rebuilt.';

comment on column public.cell_log.repro is
  'Four keys: command, commit_sha, env_digest (names and interpreter only), input_hash. No value.';

-- The two indexes the spec asks for, plus the two the check needs.
create index if not exists idx_cell_log_cell_time on public.cell_log (source_cell, ts desc);
create index if not exists idx_cell_log_trace     on public.cell_log (trace_id);
create index if not exists idx_cell_log_level     on public.cell_log (level, ts desc);
create index if not exists idx_cell_log_kind      on public.cell_log (kind, chain, ts desc);

-- ------------------------------------------------------------ append only ---

create or replace function public.cell_log_is_append_only()
returns trigger
language plpgsql
as $$
begin
  raise exception 'cell_log is append only';
end;
$$;

drop trigger if exists cell_log_no_update on public.cell_log;
create trigger cell_log_no_update
before update on public.cell_log
for each row execute function public.cell_log_is_append_only();

drop trigger if exists cell_log_no_delete on public.cell_log;
create trigger cell_log_no_delete
before delete on public.cell_log
for each row execute function public.cell_log_is_append_only();

drop trigger if exists cell_log_no_truncate on public.cell_log;
create trigger cell_log_no_truncate
before truncate on public.cell_log
for each statement execute function public.cell_log_is_append_only();

-- ------------------------------------------------------------- the writer ---

create or replace function public.cell_log_write(
  p_cell  text,
  p_token text,
  p_row   jsonb
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_cell  text := upper(btrim(coalesce(p_cell, '')));
  v_level text := lower(btrim(coalesce(p_row->>'level', 'info')));
  v_kind  text := lower(btrim(coalesce(p_row->>'kind', 'log')));
  v_trace text := btrim(coalesce(p_row->>'trace_id', ''));
  v_id    bigint;
begin
  if v_cell = '' or coalesce(p_token, '') = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_credentials');
  end if;

  if not exists (
    select 1 from public.cell_secret_cells c
     where c.cell = v_cell and c.enabled
       and c.token_hash = public.cell_token_hash(p_token)
  ) then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;

  if v_level not in ('debug','info','warn','error','fatal') then
    return jsonb_build_object('ok', false, 'code', 'bad_level');
  end if;

  if v_kind not in ('log','error','lint','build','test','trade','secret','vote') then
    return jsonb_build_object('ok', false, 'code', 'bad_kind');
  end if;

  -- One run, one id. Without it a red line cannot be followed.
  if v_trace = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_trace');
  end if;

  -- A failure must carry the four keys that make it rebuildable.
  if v_level in ('error','fatal') then
    if coalesce(p_row->'repro'->>'command', '') = ''
       or coalesce(p_row->'repro'->>'commit_sha', '') = ''
       or coalesce(p_row->'repro'->>'env_digest', '') = ''
       or coalesce(p_row->'repro'->>'input_hash', '') = '' then
      return jsonb_build_object('ok', false, 'code', 'incomplete_repro');
    end if;
  end if;

  insert into public.cell_log (
    ts, level, kind, source_cell, chain, trace_id, span_id, component, command,
    exit_code, duration_ms, message, error_type, error_detail, file, line,
    context, rule_id, rule_version, repro, commit_sha, artifact_hash
  ) values (
    coalesce((p_row->>'ts')::timestamptz, now()),
    v_level,
    v_kind,
    v_cell,
    coalesce(p_row->>'chain', ''),
    left(v_trace, 120),
    left(coalesce(p_row->>'span_id', ''), 120),
    left(coalesce(p_row->>'component', 'honeycomb'), 60),
    left(coalesce(p_row->>'command', ''), 500),
    (p_row->>'exit_code')::integer,
    (p_row->>'duration_ms')::double precision,
    left(coalesce(p_row->>'message', ''), 4000),
    left(coalesce(p_row->>'error_type', ''), 120),
    left(coalesce(p_row->>'error_detail', ''), 4000),
    left(coalesce(p_row->>'file', ''), 300),
    (p_row->>'line')::integer,
    coalesce(p_row->'context', '{}'::jsonb),
    left(coalesce(p_row->>'rule_id', ''), 60),
    left(coalesce(p_row->>'rule_version', ''), 20),
    coalesce(p_row->'repro', '{}'::jsonb),
    left(coalesce(p_row->>'commit_sha', ''), 64),
    left(coalesce(p_row->>'artifact_hash', ''), 64)
  )
  returning id into v_id;

  return jsonb_build_object('ok', true, 'id', v_id, 'trace_id', v_trace);
end;
$$;

comment on function public.cell_log_write(text, text, jsonb) is
  'The only way a row enters cell_log. Gated by the caller cell token. Appends only.';

-- -------------------------------------------------------------- the reader ---

create or replace function public.cell_log_read(
  p_cell    text,
  p_token   text,
  p_limit   integer default 200,
  p_since   timestamptz default null,
  p_failing boolean default true
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_cell  text := upper(btrim(coalesce(p_cell, '')));
  v_limit integer := least(greatest(coalesce(p_limit, 200), 1), 2000);
  v_rows  jsonb;
begin
  if v_cell = '' or coalesce(p_token, '') = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_credentials');
  end if;

  if not exists (
    select 1 from public.cell_secret_cells c
     where c.cell = v_cell and c.enabled
       and c.token_hash = public.cell_token_hash(p_token)
  ) then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;

  select coalesce(jsonb_agg(row_to_json(t)::jsonb order by t.ts desc), '[]'::jsonb)
    into v_rows
    from (
      select id, ts, level, kind, source_cell, chain, trace_id, component,
             command, exit_code, duration_ms, message, error_type, error_detail,
             file, line, context, rule_id, rule_version, repro, commit_sha
        from public.cell_log
       where (p_since is null or ts >= p_since)
         and (not coalesce(p_failing, true)
              or level in ('error','fatal')
              or kind = 'error'
              or (exit_code is not null and exit_code <> 0))
       order by ts desc
       limit v_limit
    ) t;

  return jsonb_build_object('ok', true, 'rows', v_rows, 'count', jsonb_array_length(v_rows));
end;
$$;

comment on function public.cell_log_read(text, text, integer, timestamptz, boolean) is
  'The read door for the maintenance check. Gated by the caller cell token.';

-- ------------------------------------------------------------------ locks ---

alter table public.cell_log enable row level security;

-- No policy on purpose. With row level security on and no policy, anon and
-- authenticated read nothing. Only the two functions reach a row.

revoke all on public.cell_log from anon, authenticated;

revoke all on function public.cell_log_write(text, text, jsonb) from public;
revoke all on function public.cell_log_read(text, text, integer, timestamptz, boolean) from public;
revoke all on function public.cell_log_is_append_only() from public;

-- Supabase grants execute on a new function to anon by default, so the revoke
-- from public alone is not enough. Name the two roles as well.
revoke all on function public.cell_log_write(text, text, jsonb) from anon, authenticated;
revoke all on function public.cell_log_read(text, text, integer, timestamptz, boolean) from anon, authenticated;
revoke all on function public.cell_log_is_append_only() from anon, authenticated;

grant execute on function public.cell_log_write(text, text, jsonb) to anon, authenticated;
grant execute on function public.cell_log_read(text, text, integer, timestamptz, boolean) to anon, authenticated;

-- ------------------------------------------------------------------ views ---

create or replace view public.cell_log_failures as
select ts, source_cell, chain, trace_id, kind, level, error_type, command,
       commit_sha, message
from public.cell_log
where level in ('error','fatal')
   or kind = 'error'
   or (exit_code is not null and exit_code <> 0)
order by ts desc
limit 500;

comment on view public.cell_log_failures is
  'The recent red lines, newest first. For a person, not for a bot.';

create or replace view public.cell_log_daily as
select date_trunc('day', ts) as day,
       source_cell,
       kind,
       level,
       count(*) as rows
from public.cell_log
group by 1, 2, 3, 4
order by 1 desc, 2, 3;

revoke all on public.cell_log_failures from anon, authenticated;
revoke all on public.cell_log_daily from anon, authenticated;

-- ------------------------------------------------------------------- seed ---
-- No rows. A log table starts empty and fills from a real run. A seed row
-- would be a made-up number, and this repo does not write those.
