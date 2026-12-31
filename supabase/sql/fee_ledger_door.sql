-- PURPOSE: Supabase schema or function fee ledger door for honeycomb.
-- CELL SUPABASE — the fee ledger door.
--
-- A trade that spends money must record what it spent, or the profit is a
-- guess. `public.fee_ledger` is live; this file gives it the one writer it
-- did not have.
--
-- The rules this door keeps, and why:
--
--   * no tx_hash, or a tx_hash that is not 0x and 64 hex -> refused. A fee
--     that cannot be tied to a transaction is a number with no proof.
--   * no kind, or a kind the table's check does not allow -> refused. The
--     seven kinds are the table's own check, copied here so the error names
--     the problem instead of raising a constraint error.
--   * no native_amount -> refused. A missing amount is unknown, never zero.
--   * a negative amount -> refused. A fee cannot be a refund.
--   * one row per (tx_hash, kind): the table already holds
--     `fee_ledger_tx_hash_kind_key`, and the insert is
--     `on conflict do nothing`. A retry writes nothing the second time, so a
--     network retry cannot double-count the cost.
--   * service role only. The execute grant is revoked from public, anon and
--     authenticated, and the body refuses any caller whose role is not
--     service_role, postgres or supabase_admin. This door has no token
--     parameter on purpose: a token is for the external relay, and the
--     executor is not the relay.
--
-- It does not send, sign or call a contract. The push alert on this table is
-- the existing trigger `notify_fee_ins`, which is not touched here.
--
-- APPLIED? This file cannot tell you, and it does not claim to. Q-042 records
-- the 2026-12-12 apply with its evidence. `scripts/readiness.py` reads
-- `config/live_catalog.json` and stays red on the fee path until the catalog
-- shows `/rpc/fee_ledger_write`.

create or replace function public.fee_ledger_write(p_row jsonb)
returns jsonb
language plpgsql
security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_caller  text    := coalesce(current_setting('role', true), '');
  v_tx      text    := lower(btrim(coalesce(p_row->>'tx_hash', '')));
  v_kind    text    := lower(btrim(coalesce(p_row->>'kind', '')));
  v_project text    := lower(btrim(coalesce(p_row->>'project', 'block_recovery')));
  v_chain   text    := lower(btrim(coalesce(p_row->>'chain', 'base')));
  v_symbol  text    := btrim(coalesce(p_row->>'native_symbol', ''));
  v_amount  numeric;
  v_usd     numeric;
  v_year    integer;
  v_id      bigint;
begin
  if v_caller not in ('service_role', 'postgres', 'supabase_admin') then
    return jsonb_build_object('ok', false, 'code', 'not_service_role');
  end if;

  if v_tx = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_tx_hash');
  end if;
  if v_tx !~ '^0x[0-9a-f]{64}$' then
    return jsonb_build_object('ok', false, 'code', 'bad_tx_hash');
  end if;

  if v_kind = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_kind');
  end if;
  if v_kind not in ('gas', 'swap_fee', 'flash_loan_fee', 'bridge_fee',
                    'withdrawal_fee', 'slippage', 'other') then
    return jsonb_build_object('ok', false, 'code', 'bad_kind');
  end if;

  if p_row->>'native_amount' is null or btrim(p_row->>'native_amount') = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_amount');
  end if;
  begin
    v_amount := (p_row->>'native_amount')::numeric;
  exception when others then
    return jsonb_build_object('ok', false, 'code', 'bad_amount');
  end;
  if v_amount < 0 then
    return jsonb_build_object('ok', false, 'code', 'negative_amount');
  end if;

  if v_symbol = '' then
    return jsonb_build_object('ok', false, 'code', 'missing_symbol');
  end if;
  if v_project not in ('chronos', 'block_recovery', 'honeycomb', 'relay') then
    return jsonb_build_object('ok', false, 'code', 'bad_project');
  end if;
  if v_chain = '' then
    return jsonb_build_object('ok', false, 'code', 'bad_chain');
  end if;

  begin
    v_usd := nullif(btrim(coalesce(p_row->>'usd_at_time', '')), '')::numeric;
  exception when others then
    return jsonb_build_object('ok', false, 'code', 'bad_usd');
  end;
  begin
    v_year := nullif(btrim(coalesce(p_row->>'tax_year', '')), '')::integer;
  exception when others then
    return jsonb_build_object('ok', false, 'code', 'bad_tax_year');
  end;

  -- One row per (tx_hash, kind). The unique key is already on the table, so a
  -- retry lands on the conflict and writes nothing.
  insert into public.fee_ledger
    (project, chain, kind, tx_hash, trade_hash, native_amount, native_symbol,
     usd_at_time, price_source, tax_year, deductible, detail)
  values
    (v_project, v_chain, v_kind, v_tx,
     nullif(lower(btrim(coalesce(p_row->>'trade_hash', ''))), ''),
     v_amount, v_symbol, v_usd,
     nullif(btrim(coalesce(p_row->>'price_source', '')), ''),
     v_year, coalesce((p_row->>'deductible')::boolean, true),
     coalesce(p_row->'detail', '{}'::jsonb))
  on conflict (tx_hash, kind) do nothing
  returning id into v_id;

  if v_id is null then
    select f.id into v_id
      from public.fee_ledger f
     where f.tx_hash = v_tx and f.kind = v_kind;
    return jsonb_build_object('ok', true, 'id', v_id, 'inserted', false);
  end if;

  return jsonb_build_object('ok', true, 'id', v_id, 'inserted', true);
end $fn$;

comment on function public.fee_ledger_write(jsonb) is
  'The one writer of public.fee_ledger. Service role only. Refuses a missing or malformed tx_hash, a missing or unknown kind, a missing, non-numeric or negative amount. One row per (tx_hash, kind), so a retry writes nothing twice.';

-- Only the role that runs the executor may write. Postgres grants EXECUTE to
-- PUBLIC by default, so `public` must be named here or the revoke is a no-op.
revoke all on function public.fee_ledger_write(jsonb) from public, anon, authenticated;
grant execute on function public.fee_ledger_write(jsonb) to service_role;
