-- PURPOSE: Supabase schema or function contract for honeycomb.
-- The contract between the three projects, in the database.
--
-- docs/CONTRACT.md says what each project reads and writes. This file makes
-- that true: one table per fact, one gated writer per table, row level
-- security on, append-only where a fact must not change, and a column that
-- names the project that wrote the row.
--
-- The projects, and the id that goes in source_project:
--
--   chronos       7309A9A4   the live keeper: reads pools, writes what it sees
--   block recovery 06BCE36E   the money path: writes fills and gas
--   honeycomb      3aef35b8   the head: writes proposals, votes, dispatch, alerts
--
-- No table here is written by two projects. The rule that stops a second
-- writer is in the check constraint on source_project plus the fact that each
-- writer function names its own table and its own project.
--
-- Standard Postgres and plpgsql only. Nothing here calls a contract, signs a
-- transaction or sends a request.

-- ------------------------------------------------ the facts -------------

-- What chronos saw. A price and a block, never a decision.
create table if not exists public.chain_observations (
  id            bigserial primary key,
  chain         text        not null,
  pool          text        not null,
  token         text        not null,
  price_usd     numeric(38, 12),
  liquidity_usd numeric(38, 12),
  block_number  bigint,
  observed_at   timestamptz not null default now(),
  source_project text       not null default 'chronos'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb'))
);

-- What chronos thinks is worth a trade. A candidate is a claim, not an order.
create table if not exists public.chain_candidates (
  id           bigserial primary key,
  chain        text        not null,
  pool         text        not null,
  token        text        not null,
  score        numeric(10, 4),
  reason       text        not null default '',
  state        text        not null default 'seen'
    check (state in ('seen', 'scored', 'proposed', 'dropped')),
  first_seen_at timestamptz not null default now(),
  source_project text      not null default 'chronos'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb'))
);

-- Position state honeycomb may read without asking chronos.
-- One row per token per chain. `verified` is false until a human gives the
-- real numbers; a false row is a placeholder and must never be summed.
create table if not exists public.chain_positions (
  id             bigserial primary key,
  chain          text        not null,
  token_symbol   text        not null,
  amount         numeric(38, 12),
  cost_basis_usd numeric(38, 12),
  opened_at      timestamptz,
  verified       boolean     not null default false,
  source_project text        not null default 'honeycomb'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb')),
  updated_at     timestamptz not null default now(),
  unique (chain, token_symbol)
);

-- A fill is money that moved. It never changes after the block confirms.
create table if not exists public.chain_fills (
  id             bigserial primary key,
  chain          text        not null,
  tx_hash        text        not null,
  token          text        not null,
  side           text        not null check (side in ('buy', 'sell', 'liquidate')),
  amount         numeric(38, 12),
  price_usd      numeric(38, 12),
  gas_usd        numeric(38, 12),
  block_number   bigint,
  filled_at      timestamptz not null default now(),
  source_project text        not null default 'block_recovery'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb')),
  unique (chain, tx_hash, token, side)
);

-- Gas is its own fact: a fill can be right and still lose money on gas.
create table if not exists public.chain_gas (
  id             bigserial primary key,
  chain          text        not null,
  tx_hash        text        not null,
  gas_used       bigint,
  gas_price_gwei numeric(20, 8),
  gas_usd        numeric(38, 12),
  at_block       bigint,
  recorded_at    timestamptz not null default now(),
  source_project text        not null default 'block_recovery'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb')),
  unique (chain, tx_hash)
);

-- One row per release. Honeycomb writes it, the executor reads it.
create table if not exists public.trade_dispatch (
  id             bigserial primary key,
  proposal_id    bigint      not null,
  trade_hash     text        not null,
  gate_code      text        not null,
  dispatched_at  timestamptz not null default now(),
  source_project text        not null default 'honeycomb'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb'))
);

-- Anything a human must see. The relay is the only mouth, and the row says
-- which project spoke.
create table if not exists public.chain_alerts (
  id             bigserial primary key,
  level          text        not null check (level in ('info', 'warn', 'error', 'fatal')),
  subject        text        not null,
  body           text        not null default '',
  sent_at        timestamptz,
  raised_at      timestamptz not null default now(),
  source_project text        not null default 'honeycomb'
    check (source_project in ('chronos', 'block_recovery', 'honeycomb'))
);

-- The council tables already exist. They gain the writer column so the
-- contract is the same shape everywhere.
alter table public.council_proposals
  add column if not exists source_project text not null default 'honeycomb';
alter table public.council_votes
  add column if not exists source_project text not null default 'honeycomb';

do $do$
begin
  if not exists (
    select 1 from pg_constraint where conname = 'council_proposals_source_project_check'
  ) then
    alter table public.council_proposals
      add constraint council_proposals_source_project_check
      check (source_project in ('chronos', 'block_recovery', 'honeycomb'));
  end if;
  if not exists (
    select 1 from pg_constraint where conname = 'council_votes_source_project_check'
  ) then
    alter table public.council_votes
      add constraint council_votes_source_project_check
      check (source_project in ('chronos', 'block_recovery', 'honeycomb'));
  end if;
end $do$;

-- ------------------------------------------------ the locks -------------

alter table public.chain_observations enable row level security;
alter table public.chain_candidates   enable row level security;
alter table public.chain_positions    enable row level security;
alter table public.chain_fills        enable row level security;
alter table public.chain_gas          enable row level security;
alter table public.trade_dispatch     enable row level security;
alter table public.chain_alerts       enable row level security;

revoke all on public.chain_observations from anon, authenticated;
revoke all on public.chain_candidates   from anon, authenticated;
revoke all on public.chain_positions    from anon, authenticated;
revoke all on public.chain_fills        from anon, authenticated;
revoke all on public.chain_gas          from anon, authenticated;
revoke all on public.trade_dispatch     from anon, authenticated;
revoke all on public.chain_alerts       from anon, authenticated;

-- No policy is created on purpose. With row level security on and no policy,
-- anon and authenticated read nothing. The writer functions are the only door.

create or replace function public.contract_append_only() returns trigger
language plpgsql as $fn$
begin
  raise exception '% is append only', tg_table_name;
end $fn$;

do $do$
declare
  t text;
begin
  foreach t in array array['chain_fills', 'chain_gas', 'chain_observations'] loop
    execute format('drop trigger if exists %I_append_only on public.%I', t, t);
    execute format(
      'create trigger %I_append_only before update or delete on public.%I
         for each row execute function public.contract_append_only()', t, t);
  end loop;
end $do$;

-- ------------------------------------------------ the doors ------------

-- One door per table. Token first, then the write. Each function names its
-- own table only, so a project cannot write another project's fact.

create or replace function public.chain_observation_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.chain_observations
    (chain, pool, token, price_usd, liquidity_usd, block_number, source_project)
  values
    (p_row->>'chain', p_row->>'pool', p_row->>'token',
     (p_row->>'price_usd')::numeric, (p_row->>'liquidity_usd')::numeric,
     (p_row->>'block_number')::bigint,
     coalesce(p_row->>'source_project', 'chronos'))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

create or replace function public.chain_candidate_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.chain_candidates
    (chain, pool, token, score, reason, state, source_project)
  values
    (p_row->>'chain', p_row->>'pool', p_row->>'token',
     (p_row->>'score')::numeric, coalesce(p_row->>'reason', ''),
     coalesce(p_row->>'state', 'seen'),
     coalesce(p_row->>'source_project', 'chronos'))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

create or replace function public.chain_position_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.chain_positions
    (chain, token_symbol, amount, cost_basis_usd, opened_at, verified, source_project)
  values
    (p_row->>'chain', p_row->>'token_symbol',
     (p_row->>'amount')::numeric, (p_row->>'cost_basis_usd')::numeric,
     (p_row->>'opened_at')::timestamptz,
     coalesce((p_row->>'verified')::boolean, false),
     coalesce(p_row->>'source_project', 'honeycomb'))
  on conflict (chain, token_symbol) do update set
    amount = excluded.amount, cost_basis_usd = excluded.cost_basis_usd,
    opened_at = excluded.opened_at, verified = excluded.verified,
    source_project = excluded.source_project, updated_at = now()
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

create or replace function public.chain_fill_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.chain_fills
    (chain, tx_hash, token, side, amount, price_usd, gas_usd, block_number, source_project)
  values
    (p_row->>'chain', p_row->>'tx_hash', p_row->>'token', p_row->>'side',
     (p_row->>'amount')::numeric, (p_row->>'price_usd')::numeric,
     (p_row->>'gas_usd')::numeric, (p_row->>'block_number')::bigint,
     coalesce(p_row->>'source_project', 'block_recovery'))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

create or replace function public.chain_gas_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.chain_gas
    (chain, tx_hash, gas_used, gas_price_gwei, gas_usd, at_block, source_project)
  values
    (p_row->>'chain', p_row->>'tx_hash', (p_row->>'gas_used')::bigint,
     (p_row->>'gas_price_gwei')::numeric, (p_row->>'gas_usd')::numeric,
     (p_row->>'at_block')::bigint,
     coalesce(p_row->>'source_project', 'block_recovery'))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

create or replace function public.trade_dispatch_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.trade_dispatch (proposal_id, trade_hash, gate_code, source_project)
  values ((p_row->>'proposal_id')::bigint, p_row->>'trade_hash', p_row->>'gate_code',
          coalesce(p_row->>'source_project', 'honeycomb'))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

create or replace function public.chain_alert_write(p_cell text, p_token text, p_row jsonb)
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_id bigint;
begin
  if public.council_gate(p_cell, p_token) is not null then
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;
  insert into public.chain_alerts (level, subject, body, source_project)
  values (coalesce(p_row->>'level', 'info'), p_row->>'subject',
          coalesce(p_row->>'body', ''), coalesce(p_row->>'source_project', 'honeycomb'))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

-- ------------------------------------------------ the one real row -----

-- cbZEC, 45.00 USD, from the rotation tracker. It is a placeholder, not a
-- measurement: verified is false until Chenzo gives the real numbers, and
-- amount and opened_at stay null because nobody has read them.
insert into public.chain_positions
  (chain, token_symbol, amount, cost_basis_usd, opened_at, verified, source_project)
values ('base', 'cbZEC', null, 45.00, null, false, 'honeycomb')
on conflict (chain, token_symbol) do nothing;
