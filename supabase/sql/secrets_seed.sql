-- PURPOSE: Supabase schema or function secrets seed for honeycomb.
-- CELL CORE-SECRETS — the inventory of secret names the cluster needs.
--
-- Project: cgahfflzotplqsanetbb (Chronos)
-- Safe to run twice. ON CONFLICT DO NOTHING means an active row is never
-- overwritten by this file.
--
-- Every row is state = 'declared'. A declared row has no value and cannot be
-- read: cell_secret_get() refuses with code 'not_active'.
-- This file contains no value. Not one character of one secret.
--
-- The list, in his words: wallet private keys, RPC and API keys (Alchemy,
-- Etherscan, dRPC, Uniswap, Gemini, Cloudflare, GitHub, ntfy), the relay
-- token, and the env variables each bot needs.
--
-- NOT in this list, on purpose: the Supabase service role key. A bot must
-- never hold it. It stays in one place, the edge function env.

insert into public.cell_secrets (name, scope, role, kind, owner, state, note) values

  -- wallet keys: the only rows a hunter, research or maintenance cell can never read
  ('WALLET_BASE_EXECUTOR', 'base', 'executor',    'signing', 'chenzo', 'declared',
   'The wallet the Base executor asks to sign with. The live contract 0xb157626af1afc4438222895540fad665d97c807d is a contract, not this key.'),
  ('WALLET_ARB_EXECUTOR',  'arb',  'executor',    'signing', 'chenzo', 'declared',
   'Arbitrum executor wallet. No Arbitrum cell is built yet.'),
  ('WALLET_SOL_EXECUTOR',  'sol',  'executor',    'signing', 'chenzo', 'declared',
   'Solana executor wallet. No Solana cell is built yet.'),

  -- RPC endpoints, one primary and one fallback per chain where it exists
  ('RPC_BASE_PRIMARY',     'base', 'hunter',      'rpc', 'chenzo', 'declared', 'Base RPC, primary host.'),
  ('RPC_BASE_FALLBACK',    'base', 'hunter',      'rpc', 'chenzo', 'declared', 'Base RPC, used when the primary fails.'),
  ('RPC_ARB_PRIMARY',      'arb',  'hunter',      'rpc', 'chenzo', 'declared', 'Arbitrum RPC, primary host.'),
  ('RPC_ARB_FALLBACK',     'arb',  'hunter',      'rpc', 'chenzo', 'declared', 'Arbitrum RPC, used when the primary fails.'),
  ('RPC_SOL_PRIMARY',      'sol',  'hunter',      'rpc', 'chenzo', 'declared', 'Solana RPC, primary host.'),

  -- API keys he named
  ('ALCHEMY_API_KEY',      'global', 'hunter',      'api',   'chenzo', 'declared', 'Reads chain data.'),
  ('ETHERSCAN_API_KEY',    'global', 'research',    'api',   'chenzo', 'declared', 'Reads contract and tx history.'),
  ('DRPC_API_KEY',         'global', 'hunter',      'api',   'chenzo', 'declared', 'Fallback RPC provider.'),
  ('UNISWAP_API_KEY',      'global', 'research',    'api',   'chenzo', 'declared', 'Quotes and pool data.'),
  ('GEMINI_API_KEY',       'global', 'research',    'api',   'chenzo', 'declared', 'Model calls.'),
  ('CLOUDFLARE_API_TOKEN', 'global', 'maintenance', 'api',   'chenzo', 'declared', 'Worker deploys and reads.'),
  ('GITHUB_TOKEN',         'global', 'maintenance', 'api',   'chenzo', 'declared', 'Repo reads and the commit path.'),
  ('NTFY_TOPIC',           'global', 'maintenance', 'api',   'chenzo', 'declared', 'The phone push topic. A topic with a space or a symbol is refused by the relay.'),

  -- shared tokens
  ('RELAY_TOKEN',          'global', 'maintenance', 'token', 'chenzo', 'declared', 'The Worker and the edge function share it. Never in a file or a log.'),
  ('SUPABASE_ANON_KEY',    'global', 'maintenance', 'token', 'chenzo', 'declared', 'Public client key. Held as a secret anyway so one path reads all keys.'),

  -- env variables each bot needs. Confirm every name against
  -- aave-keeper-base/.env.example before setting a value.
  ('KEEPER_DRY_RUN',           'base', 'executor', 'env', 'chenzo', 'declared', 'Keeper switch. Confirm the name against .env.example.'),
  ('KEEPER_MIN_PROFIT_WEI',    'base', 'executor', 'env', 'chenzo', 'declared', 'Keeper floor. Confirm the name against .env.example.'),
  ('KEEPER_MAX_GAS_PRICE_WEI', 'base', 'executor', 'env', 'chenzo', 'declared', 'Keeper gas cap. Confirm the name against .env.example.'),
  ('ARB_MIN_PROFIT_WEI',       'arb',  'executor', 'env', 'chenzo', 'declared', 'Arbitrum floor. Not used until a cell exists.'),
  ('ARB_MAX_GAS_PRICE_WEI',    'arb',  'executor', 'env', 'chenzo', 'declared', 'Arbitrum gas cap. Not used until a cell exists.'),
  ('SOL_MIN_LAMPORTS',         'sol',  'executor', 'env', 'chenzo', 'declared', 'Solana floor. Not used until a cell exists.'),
  ('SOL_COMPUTE_UNIT_PRICE',   'sol',  'executor', 'env', 'chenzo', 'declared', 'Solana priority fee. Not used until a cell exists.')

on conflict (name) do nothing;

-- ---------------------------------------------------------------------------
-- Register a bot so it may ask. Run this once per cell, with a token of at
-- least 32 characters that you generate. Only the SHA-256 is stored.
--
--   select public.cell_secret_register_cell(
--     'CELL BASE-EXEC',
--     'executor',
--     '<the token you generated, 32+ characters>',
--     'Base executor'
--   );
--
-- Roles: executor | hunter | research | maintenance | rotator.
-- A rotator cell serves secrets and reads none.
--
-- Then set the value for one name. This is the only path that stores a value,
-- it is service-role only, and it returns no value:
--
--   select public.cell_secret_set(
--     'RPC_BASE_PRIMARY', '<the value>', 'base', 'hunter', 'rpc'
--   );
--
-- Read the inventory and the gaps:
--   select name, scope, role, kind, state from public.cell_secrets order by kind, name;
--   select * from public.secret_gaps;          -- empty is the goal
--   select * from public.secret_audit_recent;  -- who asked, and the answer
-- ---------------------------------------------------------------------------
