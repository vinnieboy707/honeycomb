-- PURPOSE: Supabase schema or function secrets for honeycomb.
-- CELL CORE-SECRETS — one cell for every secret the cluster holds.
--
-- Project: cgahfflzotplqsanetbb (Chronos)
-- Safe to run twice: every statement is guarded.
--
-- What this file does NOT contain: a secret value. Not one. There is no
-- INSERT of material here, and no value is ever printed by these functions.
--
-- Shape: one row per secret in public.cell_secrets. The value lives in
-- Supabase Vault (vault.create_secret) and this table holds only the Vault id.
-- The pgp fallback is kept for a project without Vault, and it needs a master
-- key from outside the database (never stored here).
--
-- Reads go through public.cell_secret_get(), which is the only door:
--   * unknown cell, missing token, wrong token  -> deny
--   * unknown secret, state <> active           -> deny
--   * a signing secret for a non-executor cell  -> deny
--   * a value that will not decrypt             -> deny
--   * every decision writes one secret_audit row
--
-- Bots never hold the service role key, so row level security is a second
-- lock, not the only one.

do $$
begin
  begin execute 'create extension if not exists supabase_vault'; exception when others then null; end;
  begin execute 'create extension if not exists pgcrypto with schema extensions'; exception when others then null; end;
end $$;

-- ---------------------------------------------------------------- tables ----

-- One row per bot that may ask. Only the SHA-256 of a token is stored.
create table if not exists public.cell_secret_cells (
  cell       text primary key,
  role       text not null check (role in ('executor','hunter','research','maintenance','rotator')),
  token_hash text not null,
  enabled    boolean not null default true,
  created_at timestamptz not null default now(),
  rotated_at timestamptz,
  note       text not null default ''
);

comment on table public.cell_secret_cells is
  'One row per cell that may read a secret. Stores sha256 of the cell token, never the token.';

-- One row per secret. No value, only a Vault id (or pgp bytes in the fallback).
create table if not exists public.cell_secrets (
  id              uuid primary key default gen_random_uuid(),
  name            text not null unique,
  scope           text not null default 'global' check (scope in ('global','base','arb','sol')),
  role            text not null check (role in ('executor','hunter','research','maintenance','all')),
  kind            text not null check (kind in ('signing','rpc','api','token','env')),
  owner           text not null default 'chenzo',
  storage         text not null default 'vault' check (storage in ('vault','pgp')),
  vault_secret_id uuid,
  ciphertext      bytea,
  version         integer not null default 1,
  state           text not null default 'declared' check (state in ('declared','active','retired')),
  created_at      timestamptz not null default now(),
  rotated_at      timestamptz,
  expires_at      timestamptz,
  note            text not null default '',
  constraint cell_secrets_has_material check (
    state <> 'active'
    or vault_secret_id is not null
    or ciphertext is not null
  )
);

comment on table public.cell_secrets is
  'Secret inventory. A row may be declared with no material. A value never appears in this table when storage = vault.';

comment on column public.cell_secrets.role is
  'Which cell role may read it: executor, hunter, research, maintenance, or all.';

comment on column public.cell_secrets.kind is
  'signing = a wallet key. A signing secret is readable by an executor cell only.';

-- Append only. One row per decision, allow or deny.
create table if not exists public.secret_audit (
  id          bigserial primary key,
  ts          timestamptz not null default now(),
  cell        text not null,
  role        text not null default '',
  secret_name text not null,
  decision    text not null check (decision in ('allow','deny')),
  code        text not null default '',
  trace_id    text not null default '',
  actor       text not null default 'bot',
  source      text not null default 'cell_secret_get'
);

comment on table public.secret_audit is
  'Append only. Who asked, which cell, which secret name, allow or deny, when, which trace. Never a value.';

-- Retired Vault ids, so a rotation leaves a record instead of an orphan.
create table if not exists public.cell_secret_history (
  id              bigserial primary key,
  secret_id       uuid not null references public.cell_secrets(id),
  name            text not null,
  version         integer not null,
  vault_secret_id uuid,
  retired_at      timestamptz not null default now(),
  reason          text not null default ''
);

-- ------------------------------------------------------------- append only ---

create or replace function public.secret_audit_is_append_only()
returns trigger
language plpgsql
as $$
begin
  raise exception 'secret_audit is append only';
end;
$$;

drop trigger if exists secret_audit_no_update on public.secret_audit;
create trigger secret_audit_no_update
before update on public.secret_audit
for each row execute function public.secret_audit_is_append_only();

drop trigger if exists secret_audit_no_delete on public.secret_audit;
create trigger secret_audit_no_delete
before delete on public.secret_audit
for each row execute function public.secret_audit_is_append_only();

drop trigger if exists secret_audit_no_truncate on public.secret_audit;
create trigger secret_audit_no_truncate
before truncate on public.secret_audit
for each statement execute function public.secret_audit_is_append_only();

-- ------------------------------------------------------------- helpers -------

create or replace function public.cell_token_hash(p_token text)
returns text
language sql
immutable
as $$
  select encode(sha256(convert_to(coalesce(p_token, ''), 'UTF8')), 'hex');
$$;

create or replace function public.secret_audit_write(
  p_secret   text,
  p_cell     text,
  p_role     text,
  p_decision text,
  p_code     text,
  p_trace    text,
  p_source   text default 'cell_secret_get'
)
returns void
language sql
security definer
set search_path = public, pg_temp
as $$
  insert into public.secret_audit (cell, role, secret_name, decision, code, trace_id, source)
  values (
    left(coalesce(p_cell, ''), 80),
    left(coalesce(p_role, ''), 40),
    left(coalesce(p_secret, ''), 120),
    case when p_decision = 'allow' then 'allow' else 'deny' end,
    left(coalesce(p_code, ''), 60),
    left(coalesce(p_trace, ''), 80),
    left(coalesce(p_source, ''), 40)
  );
$$;

-- ------------------------------------------------------------- the reader ----

create or replace function public.cell_secret_get(
  p_name       text,
  p_cell       text,
  p_token      text,
  p_trace      text default null,
  p_master_key text default null
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_cell  text := upper(btrim(coalesce(p_cell, '')));
  v_name  text := upper(btrim(coalesce(p_name, '')));
  v_role  text;
  v_row   public.cell_secrets;
  v_value text;
  v_code  text;
begin
  if v_cell = '' or coalesce(p_token, '') = '' then
    perform public.secret_audit_write(v_name, v_cell, '', 'deny', 'missing_credentials', p_trace);
    return jsonb_build_object('ok', false, 'code', 'missing_credentials');
  end if;

  select c.role into v_role
    from public.cell_secret_cells c
   where c.cell = v_cell
     and c.enabled
     and c.token_hash = public.cell_token_hash(p_token);

  if v_role is null then
    perform public.secret_audit_write(v_name, v_cell, '', 'deny', 'bad_token', p_trace);
    return jsonb_build_object('ok', false, 'code', 'bad_token');
  end if;

  if v_name = '' then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', 'unknown_secret', p_trace);
    return jsonb_build_object('ok', false, 'code', 'unknown_secret');
  end if;

  select s.* into v_row from public.cell_secrets s where s.name = v_name;
  if not found then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', 'unknown_secret', p_trace);
    return jsonb_build_object('ok', false, 'code', 'unknown_secret');
  end if;

  if v_row.state <> 'active' then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', 'not_active', p_trace);
    return jsonb_build_object('ok', false, 'code', 'not_active', 'state', v_row.state);
  end if;

  if v_row.kind = 'signing' and v_role <> 'executor' then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', 'signing_role_required', p_trace);
    return jsonb_build_object('ok', false, 'code', 'signing_role_required');
  end if;

  if v_row.role <> 'all' and v_row.role <> v_role then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', 'role_denied', p_trace);
    return jsonb_build_object('ok', false, 'code', 'role_denied',
                              'needs_role', v_row.role);
  end if;

  begin
    if v_row.storage = 'vault' then
      if v_row.vault_secret_id is null then
        v_code := 'no_material';
      else
        execute 'select decrypted_secret from vault.decrypted_secrets where id = $1'
          into v_value using v_row.vault_secret_id;
      end if;
    elsif v_row.storage = 'pgp' then
      if v_row.ciphertext is null then
        v_code := 'no_material';
      elsif coalesce(p_master_key, '') = '' then
        v_code := 'backend_key_missing';
      else
        v_value := extensions.pgp_sym_decrypt(v_row.ciphertext, p_master_key);
      end if;
    else
      v_code := 'bad_storage';
    end if;
  exception when others then
    v_code := 'decrypt_failed';
  end;

  if v_code is not null then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', v_code, p_trace);
    return jsonb_build_object('ok', false, 'code', v_code);
  end if;

  if v_value is null or length(v_value) = 0 then
    perform public.secret_audit_write(v_name, v_cell, v_role, 'deny', 'decrypt_failed', p_trace);
    return jsonb_build_object('ok', false, 'code', 'decrypt_failed');
  end if;

  perform public.secret_audit_write(v_name, v_cell, v_role, 'allow', 'ok', p_trace);
  return jsonb_build_object(
    'ok', true,
    'name', v_row.name,
    'scope', v_row.scope,
    'version', v_row.version,
    'value', v_value
  );
end;
$$;

comment on function public.cell_secret_get(text, text, text, text, text) is
  'The only read door. Refuses by default and writes one secret_audit row either way.';

-- ------------------------------------------------------------- the writer ----

-- Rotation path. Callable by the service role only, never by a bot.
create or replace function public.cell_secret_set(
  p_name  text,
  p_value text,
  p_scope text default 'global',
  p_role  text default 'all',
  p_kind  text default 'api',
  p_owner text default 'chenzo',
  p_note  text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_name     text := upper(btrim(coalesce(p_name, '')));
  v_new      uuid;
  v_old_id   uuid;
  v_old_vault uuid;
  v_ver      integer;
  v_stored   text := 'vault';
begin
  if v_name = '' then
    return jsonb_build_object('ok', false, 'code', 'bad_name');
  end if;
  if coalesce(p_value, '') = '' then
    return jsonb_build_object('ok', false, 'code', 'empty_value');
  end if;

  begin
    v_new := vault.create_secret(p_value, v_name, 'CELL CORE-SECRETS ' || v_name);
  exception when others then
    v_new := null;
    v_stored := 'pgp';
    if to_regprocedure('extensions.pgp_sym_encrypt(text,text)') is null then
      return jsonb_build_object('ok', false, 'code', 'no_backend');
    end if;
    if coalesce(current_setting('app.secrets_master_key', true), '') = '' then
      return jsonb_build_object('ok', false, 'code', 'backend_key_missing');
    end if;
  end;

  select s.id, s.vault_secret_id, s.version into v_old_id, v_old_vault, v_ver
    from public.cell_secrets s where s.name = v_name;

  if v_old_id is not null then
    insert into public.cell_secret_history (secret_id, name, version, vault_secret_id, reason)
    values (v_old_id, v_name, coalesce(v_ver, 1), v_old_vault, 'rotated');
  end if;

  insert into public.cell_secrets as s
    (name, scope, role, kind, owner, storage, vault_secret_id, ciphertext, version, state, note)
  values
    (v_name, coalesce(p_scope, 'global'), coalesce(p_role, 'all'), coalesce(p_kind, 'api'),
     coalesce(p_owner, 'chenzo'), v_stored, v_new,
     case when v_stored = 'pgp'
          then extensions.pgp_sym_encrypt(p_value, current_setting('app.secrets_master_key', true))
          else null end,
     1, 'active', coalesce(p_note, ''))
  on conflict (name) do update
    set vault_secret_id = excluded.vault_secret_id,
        ciphertext      = excluded.ciphertext,
        storage         = excluded.storage,
        scope           = excluded.scope,
        role            = excluded.role,
        kind            = excluded.kind,
        version         = s.version + 1,
        state           = 'active',
        rotated_at      = now(),
        note            = excluded.note;

  return jsonb_build_object('ok', true, 'name', v_name, 'storage', v_stored,
                            'version', (select version from public.cell_secrets where name = v_name));
end;
$$;

comment on function public.cell_secret_set(text, text, text, text, text, text, text) is
  'Store or rotate one secret. Service role only. The value is never returned and never logged.';

-- Register a bot. The token is hashed here and the plain token is not kept.
create or replace function public.cell_secret_register_cell(
  p_cell  text,
  p_role  text,
  p_token text,
  p_note  text default ''
)
returns jsonb
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_cell text := upper(btrim(coalesce(p_cell, '')));
begin
  if v_cell = '' or coalesce(p_token, '') = '' then
    return jsonb_build_object('ok', false, 'code', 'bad_input');
  end if;
  if length(p_token) < 32 then
    return jsonb_build_object('ok', false, 'code', 'token_too_short',
                              'hint', 'use at least 32 characters');
  end if;
  insert into public.cell_secret_cells as c (cell, role, token_hash, note)
  values (v_cell, p_role, public.cell_token_hash(p_token), coalesce(p_note, ''))
  on conflict (cell) do update
    set role = excluded.role,
        token_hash = excluded.token_hash,
        rotated_at = now(),
        note = excluded.note;
  return jsonb_build_object('ok', true, 'cell', v_cell, 'role', p_role);
end;
$$;

comment on function public.cell_secret_register_cell(text, text, text, text) is
  'Create or rotate a cell token. Service role only. The plain token is not stored.';

-- ------------------------------------------------------------------ locks ----

alter table public.cell_secret_cells    enable row level security;
alter table public.cell_secrets         enable row level security;
alter table public.secret_audit         enable row level security;
alter table public.cell_secret_history  enable row level security;

-- No policy is created on purpose. With row level security on and no policy,
-- the anon and authenticated roles read nothing. Only the security definer
-- functions (owned by the database owner) reach the rows.

revoke all on public.cell_secret_cells   from anon, authenticated;
revoke all on public.cell_secrets        from anon, authenticated;
revoke all on public.secret_audit        from anon, authenticated;
revoke all on public.cell_secret_history from anon, authenticated;

-- Revoke from public, and from anon and authenticated by name. Supabase's own
-- default privileges grant execute on a new function to anon and authenticated,
-- so a revoke from public alone leaves the door open. That was found and closed
-- on 2026-12-12: before the second revoke, anon could call cell_secret_set.
revoke all on function public.cell_secret_get(text, text, text, text, text) from public;
revoke all on function public.cell_secret_set(text, text, text, text, text, text, text) from public;
revoke all on function public.cell_secret_register_cell(text, text, text, text) from public;
revoke all on function public.secret_audit_write(text, text, text, text, text, text, text) from public;
revoke all on function public.cell_token_hash(text) from public;
revoke all on function public.secret_audit_is_append_only() from public;

revoke all on function public.cell_secret_get(text, text, text, text, text) from anon, authenticated;
revoke all on function public.cell_secret_set(text, text, text, text, text, text, text) from anon, authenticated;
revoke all on function public.cell_secret_register_cell(text, text, text, text) from anon, authenticated;
revoke all on function public.secret_audit_write(text, text, text, text, text, text, text) from anon, authenticated;
revoke all on function public.cell_token_hash(text) from anon, authenticated;
revoke all on function public.secret_audit_is_append_only() from anon, authenticated;

-- A bot may only call the reader, and only with its own token.
grant execute on function public.cell_secret_get(text, text, text, text, text) to anon, authenticated;

-- The writer and the cell registration are for the owner's service role only.
do $$
begin
  begin
    grant execute on function public.cell_secret_set(text, text, text, text, text, text, text) to service_role;
    grant execute on function public.cell_secret_register_cell(text, text, text, text) to service_role;
  exception when others then null;
  end;
end $$;

-- ------------------------------------------------------------- the view -----

create or replace view public.secret_gaps as
select name, scope, role, kind, state
from public.cell_secrets
where state = 'declared'
order by kind, name;

comment on view public.secret_gaps is
  'Every secret still declared with no value. Empty is the goal before an executor runs.';

create or replace view public.secret_audit_recent as
select ts, cell, role, secret_name, decision, code, trace_id
from public.secret_audit
order by ts desc
limit 200;

-- Neither view is for the anon role.
revoke all on public.secret_gaps from anon, authenticated;
revoke all on public.secret_audit_recent from anon, authenticated;
