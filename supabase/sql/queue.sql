-- PURPOSE: Supabase schema or function queue for honeycomb.
-- CELL SUPABASE — the queue and the cell list, as tables.
--
-- The database is the record. GitHub is a mirror. A document is a build
-- product of these tables.
--
-- Why: the write path to GitHub refused every long table row tonight. The
-- database answered every write. So the record goes where the write works.
--
-- Shape: same fields the JSON files carry, plus a revision, an update time
-- and a row_hash. row_hash is sha256 of the canonical JSON of the row, made by
-- scripts/load_config.py. A reader can compare it and see the row arrived
-- whole.
--
-- Writes: one gated function per table. The gate is the same one cell_log
-- uses: a cell name and a token, checked against cell_secret_cells.
-- No anon, no authenticated, no policy. A person reads with the service role.

create table if not exists public.queue_rows (
  id           text primary key,
  title        text not null,
  owner_cell   text not null,
  state        text not null check (state in ('done','next','queued','blocked','open')),
  next_action  text not null default '',
  evidence     text not null default '',
  area         text not null default 'ops' check (area in ('governance','data','chains','ops')),
  row_hash     text not null check (row_hash ~ '^[0-9a-f]{64}$'),
  revision     integer not null default 1,
  updated_at   timestamptz not null default now(),
  updated_by   text not null default 'unknown'
);

create table if not exists public.queue_events (
  id         bigint generated always as identity primary key,
  queue_id   text not null,
  from_state text,
  to_state   text not null,
  revision   integer not null,
  row_hash   text not null,
  by_cell    text not null,
  at         timestamptz not null default now()
);

create table if not exists public.council_cells (
  cell        text primary key,
  tier        text not null,
  chain       text not null default '',
  role        text not null default '',
  title       text not null default '',
  owns        text not null default '',
  state       text not null,
  checkpoint  text not null default '',
  votable     boolean not null default false,
  can_sign    boolean not null default false,
  row_hash    text not null check (row_hash ~ '^[0-9a-f]{64}$'),
  revision    integer not null default 1,
  updated_at  timestamptz not null default now()
);

alter table public.queue_rows     enable row level security;
alter table public.queue_events   enable row level security;
alter table public.council_cells  enable row level security;

revoke all on public.queue_rows    from anon, authenticated;
revoke all on public.queue_events  from anon, authenticated;
revoke all on public.council_cells from anon, authenticated;

-- The trail cannot be rewritten, the same way cell_log cannot.
create or replace function public.queue_events_no_update() returns trigger
language plpgsql as $fn$
begin
  raise exception 'queue_events is append only';
end $fn$;

create or replace function public.queue_events_no_delete() returns trigger
language plpgsql as $fn$
begin
  raise exception 'queue_events is append only';
end $fn$;

drop trigger if exists queue_events_no_update on public.queue_events;
create trigger queue_events_no_update before update on public.queue_events
  for each row execute function public.queue_events_no_update();

drop trigger if exists queue_events_no_delete on public.queue_events;
create trigger queue_events_no_delete before delete on public.queue_events
  for each row execute function public.queue_events_no_delete();

-- One door for each table. Token first, then any write.
create or replace function public.queue_load(p_cell text, p_token text, p_rows jsonb)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_cell text := upper(btrim(coalesce(p_cell, '')));
  v_row  jsonb;
  v_seen integer := 0;
  v_changed integer := 0;
  v_old  public.queue_rows;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;

  for v_row in select * from jsonb_array_elements(p_rows) loop
    select * into v_old from public.queue_rows where id = v_row->>'id';
    insert into public.queue_rows (id, title, owner_cell, state, next_action, evidence, area, row_hash, updated_by)
    values (v_row->>'id', v_row->>'title', v_row->>'owner_cell', v_row->>'state',
            coalesce(v_row->>'next_action',''), coalesce(v_row->>'evidence',''),
            coalesce(v_row->>'area','ops'), v_row->>'row_hash', v_cell)
    on conflict (id) do update set
      title = excluded.title, owner_cell = excluded.owner_cell, state = excluded.state,
      next_action = excluded.next_action, evidence = excluded.evidence, area = excluded.area,
      row_hash = excluded.row_hash, updated_by = excluded.updated_by,
      revision = public.queue_rows.revision + 1, updated_at = now()
    where public.queue_rows.row_hash <> excluded.row_hash;

    v_seen := v_seen + 1;
    if v_old.id is null or v_old.row_hash <> (v_row->>'row_hash') then
      v_changed := v_changed + 1;
      insert into public.queue_events (queue_id, from_state, to_state, revision, row_hash, by_cell)
      values (v_row->>'id', v_old.state, v_row->>'state',
              coalesce(v_old.revision, 0) + 1, v_row->>'row_hash', v_cell);
    end if;
  end loop;

  return jsonb_build_object('ok', true, 'seen', v_seen, 'changed', v_changed,
    'rows_in_table', (select count(*) from public.queue_rows));
end $fn$;

create or replace function public.council_load(p_cell text, p_token text, p_cells jsonb)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_cell text := upper(btrim(coalesce(p_cell, '')));
  v_row jsonb;
  v_seen integer := 0;
  v_changed integer := 0;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;

  for v_row in select * from jsonb_array_elements(p_cells) loop
    insert into public.council_cells (cell, tier, chain, role, title, owns, state, checkpoint, votable, can_sign, row_hash)
    values (v_row->>'cell', v_row->>'tier', coalesce(v_row->>'chain',''), coalesce(v_row->>'role',''),
            coalesce(v_row->>'title',''), coalesce(v_row->>'owns',''), v_row->>'state',
            coalesce(v_row->>'checkpoint',''), coalesce((v_row->>'votable')::boolean, false),
            coalesce((v_row->>'can_sign')::boolean, false), v_row->>'row_hash')
    on conflict (cell) do update set
      tier = excluded.tier, chain = excluded.chain, role = excluded.role, title = excluded.title,
      owns = excluded.owns, state = excluded.state, checkpoint = excluded.checkpoint,
      votable = excluded.votable, can_sign = excluded.can_sign, row_hash = excluded.row_hash,
      revision = public.council_cells.revision + 1, updated_at = now()
    where public.council_cells.row_hash <> excluded.row_hash;

    v_seen := v_seen + 1;
  end loop;

  select count(*) into v_changed from public.council_cells;
  return jsonb_build_object('ok', true, 'seen', v_seen,
    'cells_in_table', v_changed);
end $fn$;

revoke all on function public.queue_load(text, text, jsonb) from anon, authenticated;
revoke all on function public.council_load(text, text, jsonb) from anon, authenticated;
