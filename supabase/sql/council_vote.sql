-- PURPOSE: Supabase schema or function council vote for honeycomb.
-- CELL COUNCIL — the vote gate. Proposals, votes, two vetoes, one hash chain.
--
-- Project: cgahfflzotplqsanetbb (Chronos)
-- Run supabase/sql/secrets.sql first: this file reuses its token table
-- (public.cell_secret_cells) and its hash function (public.cell_token_hash).
--
-- What this file does NOT contain: a secret value, a signature, or a send.
-- It records a decision. It does not act on one.
--
-- Shape:
--   * council_voters      who may vote. Empty today, so no proposal can open.
--   * council_proposals   one row per proposal, voter count frozen at open
--   * council_votes       one row per cell per proposal, append only
--   * council_verify()    walks both chains, returns the first break
--
-- Two thresholds, both stored in the row, never in code:
--   code_change  yes >= ceil(0.75 * voter_count)
--   trade        yes > voter_count / 2
-- A no, an abstain and a missing vote all count as not-yes.

do $$
begin
  begin execute 'create extension if not exists pgcrypto with schema extensions'; exception when others then null; end;
end $$;

-- ------------------------------------------------ voters ----------------

create table if not exists public.council_voters (
  cell    text primary key,
  enabled boolean not null default true,
  note    text not null default ''
);

comment on table public.council_voters is
  'The cells that may vote. One row, one vote. N is counted here at open and frozen.';

-- ------------------------------------------------ proposals -------------

create table if not exists public.council_proposals (
  id               bigserial primary key,
  ts               timestamptz not null default now(),
  kind             text not null check (kind in ('code_change','trade')),
  title            text not null check (length(btrim(title)) > 0),
  detail           text not null default '',
  requested_by     text not null,
  target_cell      text not null default '',
  target_chain     text not null default '',
  target_path      text not null default '',
  target_contract  text not null default '',
  change_hash      text not null check (change_hash ~ '^[0-9a-f]{64}$'),
  voter_count      integer not null check (voter_count > 0),
  rule             text not null check (rule in ('code_change_75pct','trade_majority')),
  votes_needed     integer not null check (votes_needed > 0),
  state            text not null default 'open'
                   check (state in ('open','passed','blocked','vetoed','expired')),
  closes_at        timestamptz not null,
  closed_at        timestamptz,
  veto_owner       text,
  veto_governance  text,
  prev_hash        text not null,
  row_hash         text not null
);

comment on table public.council_proposals is
  'One row per proposal. voter_count and votes_needed are frozen at open. State is computed by council_close(), never sent by a caller.';

create index if not exists idx_council_proposals_state on public.council_proposals (state, ts desc);
create index if not exists idx_council_proposals_hash  on public.council_proposals (kind, change_hash);

-- ------------------------------------------------ votes -----------------

create table if not exists public.council_votes (
  id          bigserial primary key,
  proposal_id bigint not null references public.council_proposals(id),
  cell        text not null,
  vote        text not null check (vote in ('yes','no','abstain')),
  reason      text not null default '',
  ts          timestamptz not null default now(),
  prev_hash   text not null,
  row_hash    text not null,
  unique (proposal_id, cell)
);

comment on constraint council_votes_proposal_id_cell_key on public.council_votes is
  'One row per cell per proposal. A second vote is a database error, not a policy.';

create index if not exists idx_council_votes_proposal on public.council_votes (proposal_id, ts);

-- ------------------------------------------------ the chain -------------

create or replace function public.council_prop_payload(p public.council_proposals)
returns jsonb
language sql immutable
as $$
  select jsonb_build_object(
    'kind', p.kind, 'title', p.title, 'detail', p.detail,
    'requested_by', p.requested_by, 'target_cell', p.target_cell,
    'target_chain', p.target_chain, 'target_path', p.target_path,
    'target_contract', p.target_contract, 'change_hash', p.change_hash,
    'voter_count', p.voter_count, 'rule', p.rule,
    'votes_needed', p.votes_needed,
    'closes_at', to_char(p.closes_at at time zone 'utc','YYYY-MM-DD"T"HH24:MI:SS"Z"'),
    'ts', to_char(p.ts at time zone 'utc','YYYY-MM-DD"T"HH24:MI:SS"Z"')
  );
$$;

create or replace function public.council_vote_payload(p public.council_votes)
returns jsonb
language sql immutable
as $$
  select jsonb_build_object(
    'proposal_id', p.proposal_id, 'cell', p.cell, 'vote', p.vote,
    'reason', p.reason,
    'ts', to_char(p.ts at time zone 'utc','YYYY-MM-DD"T"HH24:MI:SS"Z"')
  );
$$;

-- The field order here must match PROPOSAL_FIELDS in honeycomb/council.py.
create or replace function public.council_prop_hash(p_prev text, p jsonb)
returns text
language sql immutable
as $$
  select encode(sha256(convert_to(
    coalesce(p_prev,'GENESIS') || '|' ||
    array_to_string(array[
      'kind='          || coalesce(p->>'kind',''),
      'title='         || coalesce(p->>'title',''),
      'detail='        || coalesce(p->>'detail',''),
      'requested_by='  || coalesce(p->>'requested_by',''),
      'target_cell='   || coalesce(p->>'target_cell',''),
      'target_chain='  || coalesce(p->>'target_chain',''),
      'target_path='   || coalesce(p->>'target_path',''),
      'target_contract=' || coalesce(p->>'target_contract',''),
      'change_hash='   || coalesce(p->>'change_hash',''),
      'voter_count='   || coalesce(p->>'voter_count',''),
      'rule='          || coalesce(p->>'rule',''),
      'votes_needed='  || coalesce(p->>'votes_needed',''),
      'closes_at='     || coalesce(p->>'closes_at',''),
      'ts='            || coalesce(p->>'ts','')
    ], '|'), 'UTF8')), 'hex');
$$;

-- The field order here must match VOTE_FIELDS in honeycomb/council.py.
create or replace function public.council_vote_hash(p_prev text, p jsonb)
returns text
language sql immutable
as $$
  select encode(sha256(convert_to(
    coalesce(p_prev,'GENESIS') || '|' ||
    array_to_string(array[
      'proposal_id=' || coalesce(p->>'proposal_id',''),
      'cell='        || coalesce(p->>'cell',''),
      'vote='        || coalesce(p->>'vote',''),
      'reason='      || coalesce(p->>'reason',''),
      'ts='          || coalesce(p->>'ts','')
    ], '|'), 'UTF8')), 'hex');
$$;

create or replace function public.council_prop_chain()
returns trigger
language plpgsql
as $$
declare
  v_prev text;
begin
  perform pg_advisory_xact_lock(hashtext('council_proposals'));
  select p.row_hash into v_prev from public.council_proposals p order by p.id desc limit 1;
  new.prev_hash := coalesce(v_prev, 'GENESIS');
  new.row_hash  := public.council_prop_hash(new.prev_hash, public.council_prop_payload(new));
  return new;
end;
$$;

drop trigger if exists council_proposals_chain on public.council_proposals;
create trigger council_proposals_chain
before insert on public.council_proposals
for each row execute function public.council_prop_chain();

create or replace function public.council_vote_chain()
returns trigger
language plpgsql
as $$
declare
  v_prev    text;
  v_state   text;
  v_closes  timestamptz;
begin
  perform pg_advisory_xact_lock(hashtext('council_votes'));
  select p.state, p.closes_at into v_state, v_closes
    from public.council_proposals p where p.id = new.proposal_id;
  if v_state is null then
    raise exception 'council: unknown proposal %', new.proposal_id;
  end if;
  if v_state <> 'open' or now() > v_closes then
    raise exception 'council: proposal % is closed', new.proposal_id;
  end if;
  select v.row_hash into v_prev from public.council_votes v order by v.id desc limit 1;
  new.prev_hash := coalesce(v_prev, 'GENESIS');
  new.row_hash  := public.council_vote_hash(new.prev_hash, public.council_vote_payload(new));
  return new;
end;
$$;

drop trigger if exists council_votes_chain on public.council_votes;
create trigger council_votes_chain
before insert on public.council_votes
for each row execute function public.council_vote_chain();

-- ------------------------------------------------ append only -----------

create or replace function public.council_is_append_only()
returns trigger language plpgsql as $$
begin
  raise exception 'council: this row cannot be changed or removed';
end;
$$;

drop trigger if exists council_votes_no_update on public.council_votes;
create trigger council_votes_no_update before update on public.council_votes
for each row execute function public.council_is_append_only();

drop trigger if exists council_votes_no_delete on public.council_votes;
create trigger council_votes_no_delete before delete on public.council_votes
for each row execute function public.council_is_append_only();

drop trigger if exists council_votes_no_truncate on public.council_votes;
create trigger council_votes_no_truncate before truncate on public.council_votes
for each statement execute function public.council_is_append_only();

-- A proposal may move state and take a veto. Nothing else changes.
create or replace function public.council_prop_frozen()
returns trigger language plpgsql as $$
begin
  if new.kind <> old.kind or new.title <> old.title or new.detail <> old.detail
     or new.requested_by <> old.requested_by
     or new.target_cell <> old.target_cell or new.target_chain <> old.target_chain
     or new.target_path <> old.target_path or new.target_contract <> old.target_contract
     or new.change_hash <> old.change_hash or new.voter_count <> old.voter_count
     or new.rule <> old.rule or new.votes_needed <> old.votes_needed
     or new.closes_at <> old.closes_at or new.ts <> old.ts then
    raise exception 'council: the content of a proposal is frozen; open a new one';
  end if;
  if old.state <> 'open' then
    raise exception 'council: proposal % is already %', old.id, old.state;
  end if;
  return new;
end;
$$;

drop trigger if exists council_proposals_frozen on public.council_proposals;
create trigger council_proposals_frozen
before update on public.council_proposals
for each row execute function public.council_prop_frozen();

-- ------------------------------------------------ the doors ------------

create or replace function public.council_gate(p_cell text, p_token text)
returns text
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_cell text := upper(btrim(coalesce(p_cell,'')));
begin
  if v_cell = '' or coalesce(p_token,'') = '' then
    return 'missing_credentials';
  end if;
  if not exists (
    select 1 from public.cell_secret_cells c
    where c.cell = v_cell and c.enabled
      and c.token_hash = public.cell_token_hash(p_token)
  ) then
    return 'bad_token';
  end if;
  return null;
end;
$$;

create or replace function public.council_open(
  p_cell          text,
  p_token         text,
  p_kind          text,
  p_title         text,
  p_change_hash   text,
  p_detail        text default '',
  p_target_cell   text default '',
  p_target_chain  text default '',
  p_target_path   text default '',
  p_target_contract text default '',
  p_ttl_minutes   integer default 60
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_refused text;
  v_kind    text := lower(btrim(coalesce(p_kind,'')));
  v_cell    text := upper(btrim(coalesce(p_cell,'')));
  v_hash    text := lower(btrim(coalesce(p_change_hash,'')));
  v_count   integer;
  v_needed  integer;
  v_row     public.council_proposals;
begin
  v_refused := public.council_gate(p_cell, p_token);
  if v_refused is not null then
    return jsonb_build_object('ok', false, 'code', v_refused);
  end if;

  if v_kind not in ('code_change','trade') then
    return jsonb_build_object('ok', false, 'code', 'bad_kind');
  end if;
  if length(btrim(coalesce(p_title,''))) = 0 then
    return jsonb_build_object('ok', false, 'code', 'bad_title');
  end if;
  if v_hash = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_hash');
  end if;
  if v_hash !~ '^[0-9a-f]{64}$' then
    return jsonb_build_object('ok', false, 'code', 'bad_hash');
  end if;
  if v_kind = 'trade' and v_cell not in ('CELL BASE-EXEC','CELL ARB-EXEC','CELL SOL-EXEC') then
    return jsonb_build_object('ok', false, 'code', 'requester_not_executor');
  end if;

  select count(*) into v_count from public.council_voters where enabled;
  if v_count < 1 then
    return jsonb_build_object('ok', false, 'code', 'no_voters');
  end if;

  -- The two thresholds. Integer maths, same as honeycomb/council.py.
  v_needed := case when v_kind = 'code_change'
                   then (3 * v_count + 3) / 4
                   else v_count / 2 + 1 end;

  insert into public.council_proposals (
    kind, title, detail, requested_by, target_cell, target_chain,
    target_path, target_contract, change_hash, voter_count, rule,
    votes_needed, state, closes_at, prev_hash, row_hash
  ) values (
    v_kind, btrim(p_title), coalesce(p_detail,''), v_cell,
    upper(coalesce(p_target_cell,'')), lower(coalesce(p_target_chain,'')),
    coalesce(p_target_path,''), lower(coalesce(p_target_contract,'')),
    v_hash, v_count,
    case when v_kind = 'code_change' then 'code_change_75pct' else 'trade_majority' end,
    v_needed, 'open',
    now() + make_interval(mins => greatest(coalesce(p_ttl_minutes,60),1)),
    'GENESIS', 'pending'
  ) returning * into v_row;

  return jsonb_build_object(
    'ok', true, 'id', v_row.id, 'voter_count', v_row.voter_count,
    'votes_needed', v_row.votes_needed, 'row_hash', v_row.row_hash
  );
end;
$$;

create or replace function public.council_vote_cast(
  p_cell        text,
  p_token       text,
  p_proposal_id bigint,
  p_vote        text,
  p_reason      text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_refused  text;
  v_cell     text := upper(btrim(coalesce(p_cell,'')));
  v_choice   text := lower(btrim(coalesce(p_vote,'')));
  v_proposal public.council_proposals;
  v_row      public.council_votes;
begin
  v_refused := public.council_gate(p_cell, p_token);
  if v_refused is not null then
    return jsonb_build_object('ok', false, 'code', v_refused);
  end if;

  select * into v_proposal from public.council_proposals where id = p_proposal_id;
  if v_proposal.id is null then
    return jsonb_build_object('ok', false, 'code', 'unknown_proposal');
  end if;
  if v_proposal.state <> 'open' then
    return jsonb_build_object('ok', false, 'code', 'proposal_closed', 'state', v_proposal.state);
  end if;
  if now() > v_proposal.closes_at then
    update public.council_proposals set state = 'expired', closed_at = now()
      where id = p_proposal_id;
    return jsonb_build_object('ok', false, 'code', 'proposal_expired');
  end if;
  if not exists (select 1 from public.council_voters where cell = v_cell and enabled) then
    return jsonb_build_object('ok', false, 'code', 'not_a_voter');
  end if;
  if v_choice not in ('yes','no','abstain') then
    return jsonb_build_object('ok', false, 'code', 'bad_vote');
  end if;
  if exists (select 1 from public.council_votes where proposal_id = p_proposal_id and cell = v_cell) then
    return jsonb_build_object('ok', false, 'code', 'already_voted');
  end if;

  insert into public.council_votes (proposal_id, cell, vote, reason, prev_hash, row_hash)
  values (p_proposal_id, v_cell, v_choice, coalesce(p_reason,''), 'GENESIS', 'pending')
  returning * into v_row;

  return jsonb_build_object('ok', true, 'id', v_row.id, 'row_hash', v_row.row_hash);
end;
$$;

create or replace function public.council_close(
  p_cell             text,
  p_token            text,
  p_proposal_id      bigint,
  p_veto_owner       text default null,
  p_veto_governance  text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_refused  text;
  v_proposal public.council_proposals;
  v_yes      integer;
  v_no       integer;
  v_abstain  integer;
  v_state    text;
begin
  v_refused := public.council_gate(p_cell, p_token);
  if v_refused is not null then
    return jsonb_build_object('ok', false, 'code', v_refused);
  end if;

  select * into v_proposal from public.council_proposals where id = p_proposal_id;
  if v_proposal.id is null then
    return jsonb_build_object('ok', false, 'code', 'unknown_proposal');
  end if;
  if v_proposal.state <> 'open' then
    return jsonb_build_object('ok', false, 'code', 'already_closed', 'state', v_proposal.state);
  end if;

  select count(*) filter (where vote = 'yes'),
         count(*) filter (where vote = 'no'),
         count(*) filter (where vote = 'abstain')
    into v_yes, v_no, v_abstain
    from public.council_votes where proposal_id = p_proposal_id;

  if btrim(coalesce(p_veto_owner,'')) <> '' or btrim(coalesce(p_veto_governance,'')) <> '' then
    v_state := 'vetoed';
  elsif now() > v_proposal.closes_at then
    v_state := 'expired';
  elsif v_yes >= v_proposal.votes_needed then
    v_state := 'passed';
  else
    v_state := 'blocked';
  end if;

  update public.council_proposals
     set state = v_state,
         veto_owner = nullif(btrim(coalesce(p_veto_owner,'')),''),
         veto_governance = nullif(btrim(coalesce(p_veto_governance,'')),''),
         closed_at = now()
   where id = p_proposal_id;

  return jsonb_build_object(
    'ok', true, 'state', v_state, 'yes', v_yes, 'no', v_no,
    'abstain', v_abstain, 'votes_needed', v_proposal.votes_needed
  );
end;
$$;

-- Walk both chains. Return the first break, or ok.
create or replace function public.council_verify(p_cell text, p_token text)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_refused text;
  v_prev    text := 'GENESIS';
  v_row     public.council_proposals;
  v_vote    public.council_votes;
begin
  v_refused := public.council_gate(p_cell, p_token);
  if v_refused is not null then
    return jsonb_build_object('ok', false, 'code', v_refused);
  end if;

  for v_row in select * from public.council_proposals order by id loop
    if v_row.prev_hash <> v_prev then
      return jsonb_build_object('ok', false, 'table', 'council_proposals',
                                'id', v_row.id, 'code', 'broken_link');
    end if;
    if v_row.row_hash <> public.council_prop_hash(v_row.prev_hash, public.council_prop_payload(v_row)) then
      return jsonb_build_object('ok', false, 'table', 'council_proposals',
                                'id', v_row.id, 'code', 'content_changed');
    end if;
    v_prev := v_row.row_hash;
  end loop;

  v_prev := 'GENESIS';
  for v_vote in select * from public.council_votes order by id loop
    if v_vote.prev_hash <> v_prev then
      return jsonb_build_object('ok', false, 'table', 'council_votes',
                                'id', v_vote.id, 'code', 'broken_link');
    end if;
    if v_vote.row_hash <> public.council_vote_hash(v_vote.prev_hash, public.council_vote_payload(v_vote)) then
      return jsonb_build_object('ok', false, 'table', 'council_votes',
                                'id', v_vote.id, 'code', 'content_changed');
    end if;
    v_prev := v_vote.row_hash;
  end loop;

  return jsonb_build_object('ok', true);
end;
$$;

-- ------------------------------------------------ locks -----------------

alter table public.council_proposals enable row level security;
alter table public.council_votes     enable row level security;
alter table public.council_voters    enable row level security;

-- No policy on purpose. With row level security on and no policy, anon and
-- authenticated read nothing. Only the four functions reach a row.

revoke all on public.council_proposals from anon, authenticated;
revoke all on public.council_votes     from anon, authenticated;
revoke all on public.council_voters    from anon, authenticated;

revoke all on function public.council_gate(text, text) from public;
revoke all on function public.council_open(text, text, text, text, text, text, text, text, text, text, integer) from public;
revoke all on function public.council_vote_cast(text, text, bigint, text, text) from public;
revoke all on function public.council_close(text, text, bigint, text, text) from public;
revoke all on function public.council_verify(text, text) from public;

revoke all on function public.council_gate(text, text) from anon, authenticated;
revoke all on function public.council_open(text, text, text, text, text, text, text, text, text, text, integer) from anon, authenticated;
revoke all on function public.council_vote_cast(text, text, bigint, text, text) from anon, authenticated;
revoke all on function public.council_close(text, text, bigint, text, text) from anon, authenticated;
revoke all on function public.council_verify(text, text) from anon, authenticated;

grant execute on function public.council_open(text, text, text, text, text, text, text, text, text, text, integer) to anon, authenticated;
grant execute on function public.council_vote_cast(text, text, bigint, text, text) to anon, authenticated;
grant execute on function public.council_close(text, text, bigint, text, text) to anon, authenticated;
grant execute on function public.council_verify(text, text) to anon, authenticated;

-- No seed rows. council_voters stays empty until Chenzo names the cells, so
-- council_open() refuses with 'no_voters'. A made-up voter count would be a
-- made-up quorum.
