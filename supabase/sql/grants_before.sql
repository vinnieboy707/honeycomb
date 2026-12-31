-- PURPOSE: Supabase schema or function grants before for honeycomb.
-- CELL SUPABASE — the grant list as it stood on 2026-12-12, before the
-- Q-031 revoke. Keep this file. If a revoke breaks a working surface, paste
-- the lines for the one function back into the SQL editor and it returns.
--
-- Project: cgahfflzotplqsanetbb (Chronos)
-- Read back with:
--   select p.proname, has_function_privilege('anon', p.oid, 'EXECUTE')
--     from pg_proc p join pg_namespace n on n.oid = p.pronamespace
--    where n.nspname = 'public' and p.proname like 'chronos%' order by 1;
--
-- Table grants held by anon or authenticated at that time: none.
-- Function grants: every public function carried `anon=X/postgres` and
-- `authenticated=X/postgres`. Two also carried PUBLIC (`=X/postgres`):
-- council_close and council_vote_cast.

grant execute on function public.council_open(text, text, text, text, text, text, text, text, text, text, integer) to anon;
grant execute on function public.council_close(text, text, bigint, text, text) to anon;
grant execute on function public.council_vote_cast(text, text, bigint, text, text) to anon;
grant execute on function public.cell_log_write(text, text, jsonb) to anon;

-- The twelve revoked on 2026-12-12. Each is a writer with no token check in
-- its body. These lines put `anon` back if one is needed.
grant execute on function public.chronos_ai_mark_applied(uuid) to anon;
grant execute on function public.chronos_ai_prune(integer) to anon;
grant execute on function public.chronos_approve_device(text) to anon;
grant execute on function public.chronos_email(text, text, text) to anon;
grant execute on function public.chronos_login_note(text, text, text, boolean) to anon;
grant execute on function public.chronos_login_prune(integer) to anon;
grant execute on function public.chronos_login_session(text, uuid) to anon;
grant execute on function public.chronos_prune_moves() to anon;
grant execute on function public.chronos_retention() to anon;
grant execute on function public.chronos_revoke_device(text) to anon;
grant execute on function public.chronos_set_secret(text, text) to anon;
grant execute on function public.chronos_watchdog() to anon;

-- Note: `grant to anon` does not restore the PUBLIC grant that council_close
-- and council_vote_cast carried. Those two stay token-gated and callable, so
-- the PUBLIC grant is left alone on purpose. It is written here so the next
-- person knows it was there.
