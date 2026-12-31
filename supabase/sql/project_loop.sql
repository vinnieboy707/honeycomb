-- PURPOSE: Supabase schema or function project loop for honeycomb.
-- The event loop, as one spine: one stream of events, one stream of
-- instructions, one health view, and the feedback that closes the circle.
--
-- The tables project_events, project_instructions and the view
-- project_loop_health already exist. This file adds the policy the loop needs
-- (how long each project may stay quiet) and the only doors that write.
--
-- Rules kept here:
--   * one gated writer per stream, token checked before the first insert
--   * an instruction is closed once and never reopened
--   * a project never gets a second instruction for a condition that is still
--     open; the action name is the key
--   * the four projects are exactly chronos, block_recovery, honeycomb, relay

-- ------------------------------------------------ the policy ------------

create table if not exists public.project_loop_policy (
  project                 text primary key
    check (project in ('chronos', 'block_recovery', 'honeycomb', 'relay')),
  role                    text not null
    check (role in ('executor', 'hunter', 'research', 'maintenance', 'rotator')),
  trusted_local           boolean not null default false,
  expected_seconds        integer not null check (expected_seconds > 0),
  instruction_limit_hours integer not null check (instruction_limit_hours > 0),
  updated_at              timestamptz not null default now()
);

comment on column public.project_loop_policy.role is
  'A mapping, not a new role: a project borrows one of the five existing cell roles so the token check can use the same door. chronos -> executor, block_recovery -> maintenance, honeycomb -> research, relay -> rotator.';

comment on column public.project_loop_policy.trusted_local is
  'True when the project runs on Chenzo''s own machine and already holds the service key, so a service_role caller writes without a cell token. False for relay, the only external caller: it keeps its cell token because Cloudflare must never hold a master key.';

alter table public.project_loop_policy enable row level security;
revoke all on public.project_loop_policy from anon, authenticated;

insert into public.project_loop_policy
  (project, role, trusted_local, expected_seconds, instruction_limit_hours)
values ('chronos', 'executor', true, 300, 2),
       ('block_recovery', 'maintenance', true, 300, 2),
       ('honeycomb', 'research', true, 600, 4),
       ('relay', 'rotator', false, 900, 4)
on conflict (project) do update
  set role = excluded.role,
      trusted_local = excluded.trusted_local,
      expected_seconds = excluded.expected_seconds,
      instruction_limit_hours = excluded.instruction_limit_hours,
      updated_at = now();

-- Three local cells were created and then removed: a token held only as a hash
-- in this database cannot be handed to a process outside it, so the lock had
-- no key. The local projects trust the service key instead. CELL RELAY stays,
-- because the relay is the only caller that is not on this machine.
delete from public.cell_secret_cells
 where cell in ('CELL CHRONOS', 'CELL BLOCK_RECOVERY', 'CELL HONEYCOMB');

-- ------------------------------------------------ the doors ------------

-- One event. The project name is the cell the token must belong to, so a
-- project cannot write another project's beat.
create or replace function public.loop_event_write(
  p_project  text,
  p_kind     text,
  p_severity text,
  p_subject  text,
  p_detail   jsonb,
  p_token    text
) returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_project  text := lower(btrim(coalesce(p_project, '')));
  v_severity text := lower(btrim(coalesce(p_severity, 'info')));
  v_role     text;
  v_cell     text;
  v_local    boolean;
  v_caller   text;
  v_id       bigint;
begin
  if v_project not in ('chronos', 'block_recovery', 'honeycomb', 'relay') then
    return jsonb_build_object('ok', false, 'code', 'bad_project');
  end if;
  if v_severity not in ('debug', 'info', 'warn', 'error', 'fatal') then
    return jsonb_build_object('ok', false, 'code', 'bad_severity');
  end if;
  -- Trust is where the code runs, not which project it claims to be. A local
  -- project already holds the service key, so it writes without a cell token.
  -- The relay is external, so it always needs its own cell token.
  select role, trusted_local into v_role, v_local
    from public.project_loop_policy where project = v_project;
  v_caller := coalesce(nullif(current_setting('role', true), 'none'), 'postgres');
  if not (coalesce(v_local, false)
          and v_caller in ('service_role', 'postgres', 'supabase_admin')) then
    v_cell := 'CELL ' || upper(v_project);
    if public.council_gate(v_cell, p_token) is not null then
      return jsonb_build_object('ok', false, 'code', 'bad_token');
    end if;
    if not exists (select 1 from public.cell_secret_cells c
                    where c.cell = v_cell and c.role = v_role and c.enabled) then
      return jsonb_build_object('ok', false, 'code', 'bad_role');
    end if;
  end if;
  insert into public.project_events (project, kind, severity, subject, detail)
  values (v_project, coalesce(p_kind, 'status'), v_severity,
          coalesce(p_subject, ''), coalesce(p_detail, '{}'::jsonb))
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

-- One instruction. Refuses a second one while the same action is still open
-- for the same project.
create or replace function public.loop_instruction_write(
  p_project text,
  p_action  text,
  p_reason  text,
  p_payload jsonb,
  p_token   text
) returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_project text := lower(btrim(coalesce(p_project, '')));
  v_action  text := lower(btrim(coalesce(p_action, '')));
  v_role    text;
  v_cell    text;
  v_local   boolean;
  v_caller  text;
  v_id      bigint;
begin
  if v_project not in ('chronos', 'block_recovery', 'honeycomb', 'relay') then
    return jsonb_build_object('ok', false, 'code', 'bad_project');
  end if;
  if v_action = '' then
    return jsonb_build_object('ok', false, 'code', 'bad_action');
  end if;
    select role, trusted_local into v_role, v_local
    from public.project_loop_policy where project = v_project;
  v_caller := coalesce(nullif(current_setting('role', true), 'none'), 'postgres');
  if not (coalesce(v_local, false)
          and v_caller in ('service_role', 'postgres', 'supabase_admin')) then
    v_cell := 'CELL ' || upper(v_project);
    if public.council_gate(v_cell, p_token) is not null then
      return jsonb_build_object('ok', false, 'code', 'bad_token');
    end if;
    if not exists (select 1 from public.cell_secret_cells c
                    where c.cell = v_cell and c.role = v_role and c.enabled) then
      return jsonb_build_object('ok', false, 'code', 'bad_role');
    end if;
  end if;
  if exists (select 1 from public.project_instructions i
    where i.project = v_project and i.action = v_action
      and i.state in ('open', 'taken')
  ) then
    return jsonb_build_object('ok', false, 'code', 'already_open');
  end if;
  insert into public.project_instructions (project, action, reason, payload, created_by)
  values (v_project, v_action, coalesce(p_reason, ''), coalesce(p_payload, '{}'::jsonb),
          'honeycomb')
  returning id into v_id;
  return jsonb_build_object('ok', true, 'id', v_id);
end $fn$;

-- One close. A closed row is final: it cannot be closed twice or reopened.
create or replace function public.loop_instruction_close(
  p_id     bigint,
  p_state  text,
  p_result jsonb,
  p_token  text
) returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_state text := lower(btrim(coalesce(p_state, '')));
  v_row   public.project_instructions;
  v_role  text;
  v_cell  text;
  v_local boolean;
  v_caller text;
begin
  if v_state not in ('done', 'failed', 'cancelled') then
    return jsonb_build_object('ok', false, 'code', 'bad_state');
  end if;
  select * into v_row from public.project_instructions where id = p_id;
  if v_row.id is null then
    return jsonb_build_object('ok', false, 'code', 'not_found');
  end if;
  if v_row.state in ('done', 'failed', 'cancelled') then
    return jsonb_build_object('ok', false, 'code', 'already_closed',
                              'state', v_row.state, 'closed_at', v_row.closed_at);
  end if;
  -- the same trust rule: the row names a project, the policy says whether that
  -- project is local, and the cell is derived here, never taken from the caller.
  select role, trusted_local into v_role, v_local
    from public.project_loop_policy where project = v_row.project;
  v_caller := coalesce(nullif(current_setting('role', true), 'none'), 'postgres');
  if not (coalesce(v_local, false)
          and v_caller in ('service_role', 'postgres', 'supabase_admin')) then
    v_cell := 'CELL ' || upper(v_row.project);
    if public.council_gate(v_cell, p_token) is not null then
      return jsonb_build_object('ok', false, 'code', 'bad_token');
    end if;
    if not exists (select 1 from public.cell_secret_cells c
                    where c.cell = v_cell and c.role = v_role and c.enabled) then
      return jsonb_build_object('ok', false, 'code', 'bad_role');
    end if;
  end if;
  update public.project_instructions
     set state = v_state, result = coalesce(p_result, '{}'::jsonb), closed_at = now()
   where id = p_id and state in ('open', 'taken');
  return jsonb_build_object('ok', true, 'id', p_id, 'state', v_state);
end $fn$;

-- ------------------------------------------------ the feedback ----------

-- Read the health view, decide one thing per project, write one instruction
-- each. Never a second for a condition that is still open. The function is
-- not anon-executable: it is the head's own loop, run as the definer.
create or replace function public.loop_feedback()
returns jsonb
language plpgsql security definer
set search_path to 'public', 'pg_temp'
as $fn$
declare
  v_written jsonb := '[]'::jsonb;
  v_row     record;
  v_policy  record;
  v_action  text;
  v_reason  text;
  v_age     numeric;
  v_oldest  numeric;
  v_oldest_id bigint;
  v_id      bigint;
begin
  for v_row in
    select h.project, h.last_event, coalesce(h.errors_1h, 0) as errors_1h
    from public.project_loop_health h
    where h.project in ('chronos', 'block_recovery', 'honeycomb', 'relay')
    order by array_position(array['chronos','block_recovery','honeycomb','relay'], h.project)
  loop
    select * into v_policy from public.project_loop_policy where project = v_row.project;
    if v_policy.project is null then
      continue;
    end if;

    v_action := '';
    v_reason := '';
    v_age := case when v_row.last_event is null then null
                  else extract(epoch from (now() - v_row.last_event)) end;

    if v_row.errors_1h > 0 then
      v_action := 'errors_present';
      v_reason := format('%s error(s) in the last hour', v_row.errors_1h);
    else
      select extract(epoch from (now() - i.created_at)), i.id
        into v_oldest, v_oldest_id
        from public.project_instructions i
       where i.project = v_row.project and i.state in ('open', 'taken')
       order by i.created_at asc
       limit 1;
      if v_oldest is not null and v_oldest > v_policy.instruction_limit_hours * 3600 then
        v_action := 'instruction_stuck';
        v_reason := format('instruction %s is open after %.1fh, limit %sh',
                           v_oldest_id, v_oldest / 3600.0, v_policy.instruction_limit_hours);
      elsif v_age is null then
        v_action := 'heartbeat_missing';
        v_reason := 'no event on record for this project';
      elsif v_age > v_policy.expected_seconds then
        v_action := 'heartbeat_missing';
        v_reason := format('last event %ss ago, expected every %ss',
                           round(v_age)::bigint, v_policy.expected_seconds);
      end if;
    end if;

    if v_action = '' then
      continue;
    end if;

    -- never a second instruction for a condition that is still open
    if exists (
      select 1 from public.project_instructions i
      where i.project = v_row.project and i.action = v_action
        and i.state in ('open', 'taken')
    ) then
      continue;
    end if;

    insert into public.project_instructions (project, action, reason, payload, created_by)
    values (v_row.project, v_action, v_reason,
            jsonb_build_object(
              'expected_seconds', v_policy.expected_seconds,
              'instruction_limit_hours', v_policy.instruction_limit_hours,
              'errors_1h', v_row.errors_1h,
              'last_event', v_row.last_event,
              'decided_at', to_char(now() at time zone 'utc', 'YYYY-MM-DD"T"HH24:MI:SS"Z"')),
            'honeycomb')
    returning id into v_id;

    v_written := v_written || jsonb_build_array(
      jsonb_build_object('id', v_id, 'project', v_row.project,
                         'action', v_action, 'reason', v_reason));
  end loop;

  return v_written;
end $fn$;

-- `from public` is the line that matters: Postgres grants EXECUTE to PUBLIC
-- on a new function, so revoking from anon alone leaves the door open.
revoke all on function public.loop_feedback() from public, anon, authenticated;
revoke all on function public.loop_event_write(text, text, text, text, jsonb, text) from public, anon, authenticated;
revoke all on function public.loop_instruction_write(text, text, text, jsonb, text) from public, anon, authenticated;
revoke all on function public.loop_instruction_close(bigint, text, jsonb, text) from public, anon, authenticated;
