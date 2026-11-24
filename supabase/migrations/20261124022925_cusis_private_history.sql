alter table cusis.conversations
  add column created_at timestamptz not null default now(),
  add column expires_at timestamptz not null default now() + interval '30 days',
  add column deleted_at timestamptz;
create index cusis_conversation_owner_history on cusis.conversations(owner_id, created_at desc) where deleted_at is null;
create index cusis_conversation_expiry on cusis.conversations(expires_at);
create index cusis_conversation_deleted on cusis.conversations(deleted_at) where deleted_at is not null;
grant update (deleted_at) on cusis.conversations to service_role;
grant select (id, owner_id, created_at, expires_at) on cusis.conversations to authenticated;

create policy own_current_conversations on cusis.conversations for select to authenticated
  using ((select auth.uid()) = owner_id and deleted_at is null and expires_at > now());
create policy own_consent on cusis.agent_consents for select to authenticated
  using ((select auth.uid()) = owner_id);
create policy own_planner_state on cusis.planner_state for select to authenticated
  using ((select auth.uid()) = owner_id);
create policy own_turn_receipts on cusis.turns for select to authenticated
  using ((select auth.uid()) = owner_id and exists (
    select 1 from cusis.conversations c where c.id = conversation_id and c.owner_id = (select auth.uid())
  ));
create policy own_proposals on cusis.write_proposals for select to authenticated
  using (exists (select 1 from cusis.turns t where t.id = turn_id and t.owner_id = (select auth.uid())));
create policy own_saved_plans on cusis.saved_plans for select to authenticated
  using (exists (select 1 from cusis.write_proposals p where p.id = proposal_id));

create table cusis.encrypted_turns (
  turn_id uuid primary key references cusis.turns(id) on delete cascade,
  owner_id uuid not null,
  conversation_id uuid not null,
  ordinal bigint generated always as identity,
  created_at timestamptz not null default now(),
  envelope jsonb not null check (jsonb_typeof(envelope) = 'object' and pg_column_size(envelope) <= 4000000),
  foreign key (owner_id, conversation_id) references cusis.conversations(owner_id, id) on delete cascade
);
create unique index cusis_encrypted_turns_history on cusis.encrypted_turns(conversation_id, ordinal desc);
alter table cusis.encrypted_turns enable row level security;
create policy own_encrypted_turns on cusis.encrypted_turns for select to authenticated
  using ((select auth.uid()) = owner_id and exists (
    select 1 from cusis.conversations c where c.id = conversation_id and c.owner_id = (select auth.uid())
  ));
revoke all on cusis.encrypted_turns from public, anon, authenticated, service_role;
grant select, insert, delete on cusis.encrypted_turns to service_role;
grant delete on cusis.write_proposals to service_role;

create function cusis.lock_current_conversation(p_owner uuid, p_conversation uuid)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  perform 1 from cusis.conversations where id = p_conversation and owner_id = p_owner
    and deleted_at is null and expires_at > clock_timestamp() for share;
  return found;
end;
$$;

create function cusis.store_encrypted_turn(p_owner uuid, p_conversation uuid, p_turn uuid, p_envelope jsonb)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  if not cusis.lock_current_conversation(p_owner, p_conversation) then return false; end if;
  if not exists (select 1 from cusis.turns where id = p_turn and owner_id = p_owner
      and conversation_id = p_conversation and status in ('complete', 'approval_required')) then
    return false;
  end if;
  insert into cusis.encrypted_turns(owner_id, conversation_id, turn_id, envelope)
    values (p_owner, p_conversation, p_turn, p_envelope) on conflict (turn_id) do nothing;
  return true;
end;
$$;

-- Proposal review uses the same revision/consent/expiry checks as agent writes.
-- A manually requested change uses a zero-token receipt.
create function cusis.stage_manual_proposal(
  p_owner uuid, p_conversation uuid, p_request uuid, p_snapshot uuid, p_revision bigint,
  p_consent text, p_tool text, p_arguments jsonb
) returns uuid language plpgsql security invoker set search_path = '' as $$
declare
  turn uuid;
  proposal uuid;
  consent_at timestamptz;
begin
  if p_tool is null or p_tool not in ('update_profile', 'set_constraints')
    or not cusis.lock_current_conversation(p_owner, p_conversation) then return null; end if;
  select accepted_at into consent_at from cusis.agent_consents where owner_id = p_owner and version = p_consent for share;
  if not found then return null; end if;
  select p.id into proposal from cusis.turns t join cusis.write_proposals p on p.turn_id = t.id
    where t.conversation_id = p_conversation and t.request_id = p_request and p.tool = p_tool
      and p.arguments = p_arguments and p.status = 'pending' and p.expires_at > clock_timestamp()
      and t.consent_accepted_at = consent_at;
  if found then return proposal; end if;
  insert into cusis.planner_state(owner_id) values (p_owner) on conflict do nothing;
  perform 1 from cusis.planner_state where owner_id = p_owner and revision = p_revision for share;
  if not found then return null; end if;
  insert into cusis.turns(owner_id, conversation_id, request_id, snapshot_id, state_revision,
    consent_version, consent_accepted_at, expires_at, admission_day, reserved_tokens, actual_tokens, status)
    values (p_owner, p_conversation, p_request, p_snapshot, p_revision, p_consent, consent_at, clock_timestamp(),
      (clock_timestamp() at time zone 'UTC')::date, 1, 0, 'approval_required')
    on conflict (conversation_id, request_id) do nothing returning id into turn;
  if turn is null then return null; end if;
  insert into cusis.write_proposals(turn_id, tool, arguments)
    values (turn, p_tool, p_arguments) returning id into proposal;
  return proposal;
end;
$$;

create function cusis.list_pending_proposals(p_owner uuid, p_conversation uuid, p_consent text)
returns table (id uuid, tool text, arguments jsonb, plan jsonb)
language sql stable security invoker set search_path = '' as $$
  select p.id, p.tool, p.arguments, p.plan
    from cusis.write_proposals p join cusis.turns t on t.id = p.turn_id
    join cusis.conversations c on c.id = t.conversation_id and c.owner_id = t.owner_id
    join cusis.planner_state s on s.owner_id = t.owner_id and s.revision = t.state_revision
    join cusis.agent_consents a on a.owner_id = t.owner_id and a.version = t.consent_version
      and a.accepted_at = t.consent_accepted_at
    where t.owner_id = p_owner and t.conversation_id = p_conversation and a.version = p_consent
      and c.deleted_at is null and c.expires_at > now()
      and p.status = 'pending' and p.expires_at > now()
    order by p.expires_at desc;
$$;

create function cusis.delete_conversation_history(p_owner uuid, p_conversation uuid default null)
returns integer language plpgsql security invoker set search_path = '' as $$
declare
  deleted_count integer;
begin
  update cusis.conversations set deleted_at = clock_timestamp()
    where owner_id = p_owner and (p_conversation is null or id = p_conversation) and deleted_at is null;
  get diagnostics deleted_count = row_count;
  delete from cusis.encrypted_turns h using cusis.conversations c
    where h.owner_id = p_owner and h.conversation_id = c.id and c.deleted_at is not null;
  delete from cusis.write_proposals p using cusis.turns t, cusis.conversations c
    where p.turn_id = t.id and t.owner_id = p_owner and t.conversation_id = c.id and c.deleted_at is not null;
  return deleted_count;
end;
$$;

create function cusis.delete_planner_profile(p_owner uuid)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  update cusis.planner_state set profile = null, constraints = null, revision = revision + 1
    where owner_id = p_owner;
  delete from cusis.write_proposals p using cusis.turns t
    where p.turn_id = t.id and t.owner_id = p_owner and p.tool in ('update_profile', 'set_constraints');
  return true;
end;
$$;

revoke all on function cusis.lock_current_conversation(uuid, uuid),
  cusis.store_encrypted_turn(uuid, uuid, uuid, jsonb),
  cusis.stage_manual_proposal(uuid, uuid, uuid, uuid, bigint, text, text, jsonb),
  cusis.list_pending_proposals(uuid, uuid, text),
  cusis.delete_conversation_history(uuid, uuid), cusis.delete_planner_profile(uuid)
  from public, anon, authenticated;
grant execute on function cusis.lock_current_conversation(uuid, uuid),
  cusis.store_encrypted_turn(uuid, uuid, uuid, jsonb),
  cusis.stage_manual_proposal(uuid, uuid, uuid, uuid, bigint, text, text, jsonb),
  cusis.list_pending_proposals(uuid, uuid, text),
  cusis.delete_conversation_history(uuid, uuid), cusis.delete_planner_profile(uuid)
  to service_role;

create or replace function cusis.claim_turn(
  p_owner uuid, p_conversation uuid, p_request uuid, p_consent text,
  p_lease_seconds integer, p_global_limit integer, p_reserve integer, p_daily_limit integer,
  p_allow_new boolean
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  instant timestamptz;
  budget_day date;
  existing cusis.turns%rowtype;
  state cusis.planner_state%rowtype;
  pending cusis.write_proposals%rowtype;
  consent_at timestamptz;
  snapshot uuid;
  active_count bigint;
  owned_count bigint;
begin
  if p_lease_seconds is null or p_lease_seconds not between 5 and 180
    or p_global_limit is null or p_global_limit not between 1 and 1000
    or p_reserve is null or p_reserve <= 0 or p_daily_limit is null or p_daily_limit < p_reserve
    or p_allow_new is null then
    raise exception 'Invalid agent limits';
  end if;

  perform pg_advisory_xact_lock(954715, 1);
  instant := clock_timestamp();
  budget_day := (instant at time zone 'UTC')::date;

  if not cusis.lock_current_conversation(p_owner, p_conversation) then
    return jsonb_build_object('kind', 'rejected', 'reason', 'forbidden');
  end if;
  select accepted_at into consent_at from cusis.agent_consents where owner_id = p_owner and version = p_consent for share;
  if not found then
    return jsonb_build_object('kind', 'rejected', 'reason', 'consent_required');
  end if;

  select * into existing from cusis.turns where conversation_id = p_conversation and request_id = p_request;
  if found then
    select * into pending from cusis.write_proposals where turn_id = existing.id and status = 'pending'
      and expires_at > instant and existing.consent_version = p_consent and existing.consent_accepted_at = consent_at
      and exists (select 1 from cusis.planner_state where owner_id = p_owner and revision = existing.state_revision);
    return jsonb_strip_nulls(jsonb_build_object(
      'kind', 'replay',
      'receipt', jsonb_build_object('turnId', existing.id, 'proposalId', pending.id,
        'status', case when existing.status = 'active' and existing.expires_at <= instant
          then 'expired' else existing.status end),
      'proposal', case when pending.id is not null then jsonb_build_object(
        'tool', pending.tool, 'arguments', pending.arguments, 'plan', pending.plan
      ) end
    ));
  end if;
  if not p_allow_new then return '{"kind":"missing"}'::jsonb; end if;
  update cusis.turns set status = 'expired' where status = 'active' and expires_at <= instant;
  if exists (select 1 from cusis.turns where conversation_id = p_conversation and status = 'active') then
    return jsonb_build_object('kind', 'rejected', 'reason', 'turn_in_progress');
  end if;
  select count(*), count(*) filter (where owner_id = p_owner) into active_count, owned_count
    from cusis.turns where status = 'active';
  if active_count >= p_global_limit or owned_count >= 2 then
    return jsonb_build_object('kind', 'rejected', 'reason', 'busy');
  end if;
  if (select coalesce(sum(coalesce(actual_tokens, reserved_tokens)), 0)
      from cusis.turns where owner_id = p_owner and admission_day = budget_day) + p_reserve > p_daily_limit then
    return jsonb_build_object('kind', 'rejected', 'reason', 'token_budget');
  end if;
  select snapshot_id into snapshot from cusis.current_snapshot;
  if snapshot is null then
    return jsonb_build_object('kind', 'rejected', 'reason', 'catalog_unavailable');
  end if;
  insert into cusis.planner_state(owner_id) values (p_owner) on conflict do nothing;
  select * into strict state from cusis.planner_state where owner_id = p_owner;
  insert into cusis.turns(owner_id, conversation_id, request_id, snapshot_id, state_revision,
      consent_version, consent_accepted_at, expires_at, admission_day, reserved_tokens)
    values (p_owner, p_conversation, p_request, snapshot, state.revision,
      p_consent, consent_at, instant + make_interval(secs => p_lease_seconds), budget_day, p_reserve)
    returning * into existing;
  return jsonb_build_object('kind', 'accepted', 'turnId', existing.id, 'lease', existing.lease,
    'snapshot', snapshot, 'profile', state.profile, 'constraints', state.constraints);
end;
$$;

create or replace function cusis.consume_tokens(
  p_turn uuid, p_lease uuid, p_status text, p_actual integer, p_proposal jsonb default null
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  existing cusis.turns%rowtype;
  proposal uuid;
begin
  if p_status is null or p_status not in ('complete', 'approval_required', 'busy', 'cancelled', 'failed')
    or (p_status = 'approval_required') <> (p_proposal is not null) or p_actual < 0 then
    raise exception 'Invalid turn settlement';
  end if;

  perform pg_advisory_xact_lock(954715, 1);
  select * into existing from cusis.turns where id = p_turn and lease = p_lease;
  if not found then raise exception 'Invalid turn lease'; end if;
  -- Take the conversation lock before locking its turn, including tombstones.
  perform 1 from cusis.conversations where id = existing.conversation_id for share;
  select * into existing from cusis.turns where id = p_turn and lease = p_lease for update;
  if not found then raise exception 'Invalid turn lease'; end if;
  if existing.status = 'active' and existing.expires_at <= clock_timestamp() then
    update cusis.turns set status = 'expired' where id = existing.id returning * into existing;
  end if;
  if existing.status = 'active' then
    perform 1 from cusis.agent_consents where owner_id = existing.owner_id
      and version = existing.consent_version and accepted_at = existing.consent_accepted_at for share;
    if not found or not cusis.lock_current_conversation(existing.owner_id, existing.conversation_id) then
      p_status := 'cancelled';
      p_proposal := null;
    end if;
    if p_proposal is not null then
      perform 1 from cusis.planner_state where owner_id = existing.owner_id and revision = existing.state_revision for share;
      if not found then
        p_status := 'cancelled';
        p_proposal := null;
      end if;
    end if;
    update cusis.turns set status = p_status, actual_tokens = p_actual
      where id = existing.id returning * into existing;
    if p_proposal is not null then
      insert into cusis.write_proposals(turn_id, tool, arguments, plan)
        values (existing.id, p_proposal->>'tool', p_proposal->'arguments', p_proposal->'plan')
        returning id into proposal;
    end if;
  else
    select id into proposal from cusis.write_proposals where turn_id = existing.id and status = 'pending'
      and expires_at > clock_timestamp();
  end if;
  return jsonb_strip_nulls(jsonb_build_object('turnId', existing.id, 'status', existing.status, 'proposalId', proposal));
end;
$$;

create or replace function cusis.decide_proposal(
  p_owner uuid, p_conversation uuid, p_proposal uuid, p_consent text, p_approved boolean
) returns text language plpgsql security invoker set search_path = '' as $$
declare
  proposal cusis.write_proposals%rowtype;
  original cusis.turns%rowtype;
  state cusis.planner_state%rowtype;
begin
  if p_approved is null then raise exception 'Missing decision'; end if;
  if not cusis.lock_current_conversation(p_owner, p_conversation) then return 'not_found'; end if;
  select p.* into proposal from cusis.write_proposals p
    join cusis.turns t on t.id = p.turn_id
    where p.id = p_proposal and t.owner_id = p_owner and t.conversation_id = p_conversation;
  if not found then return 'not_found'; end if;
  select * into strict original from cusis.turns where id = proposal.turn_id;
  perform 1 from cusis.agent_consents where owner_id = p_owner and version = p_consent
    and accepted_at = original.consent_accepted_at for share;
  if not found or original.consent_version <> p_consent then return 'consent_required'; end if;
  select * into strict state from cusis.planner_state where owner_id = p_owner for update;
  select * into proposal from cusis.write_proposals where id = p_proposal for update;
  if not found then return 'not_found'; end if;
  if proposal.status <> 'pending' then return proposal.status; end if;
  if proposal.expires_at <= clock_timestamp() or state.revision <> original.state_revision then
    update cusis.write_proposals set status = 'stale' where id = proposal.id;
    return 'stale';
  end if;
  if not p_approved then
    update cusis.write_proposals set status = 'denied' where id = proposal.id;
    return 'denied';
  end if;
  if proposal.tool = 'save_plan' then
    insert into cusis.saved_plans(proposal_id) values (proposal.id);
  else
    update cusis.planner_state set revision = revision + 1,
      profile = case when proposal.tool = 'update_profile' then proposal.arguments else profile end,
      constraints = case when proposal.tool = 'set_constraints' then proposal.arguments else constraints end
      where owner_id = p_owner;
  end if;
  update cusis.write_proposals set status = 'applied' where id = proposal.id;
  return 'applied';
end;
$$;

-- History, the receipt and any proposal succeed or roll back together.
create function cusis.finish_private_turn(
  p_turn uuid, p_lease uuid, p_status text, p_actual integer, p_proposal jsonb, p_envelope jsonb
) returns jsonb language plpgsql security invoker set search_path = '' as $$
declare
  receipt jsonb;
  settled cusis.turns%rowtype;
begin
  receipt := cusis.consume_tokens(p_turn, p_lease, p_status, p_actual, p_proposal);
  if receipt->>'status' in ('complete', 'approval_required') then
    select * into strict settled from cusis.turns where id = p_turn;
    if not cusis.store_encrypted_turn(settled.owner_id, settled.conversation_id, p_turn, p_envelope) then
      raise exception 'History unavailable for turn';
    end if;
  end if;
  return receipt;
end;
$$;
revoke all on function cusis.finish_private_turn(uuid, uuid, text, integer, jsonb, jsonb) from public, anon, authenticated;
grant execute on function cusis.finish_private_turn(uuid, uuid, text, integer, jsonb, jsonb) to service_role;

-- Keep only the quota receipts of explicitly deleted conversations until the
-- budget day ends. Expired conversations and all their content are purged.
select cron.schedule('autocusis-history-retention', '37 * * * *', $job$
  delete from cusis.encrypted_turns h using cusis.conversations c
    where h.conversation_id = c.id and c.expires_at <= now();
  delete from cusis.write_proposals p using cusis.turns t, cusis.conversations c
    where p.turn_id = t.id and t.conversation_id = c.id and c.expires_at <= now();
  delete from cusis.conversations where least(expires_at, deleted_at)
    < date_trunc('day', now() at time zone 'UTC') at time zone 'UTC';
$job$);
