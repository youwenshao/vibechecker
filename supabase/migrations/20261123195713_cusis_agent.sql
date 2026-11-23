create table cusis.agent_consents (
  owner_id uuid primary key references auth.users(id) on delete cascade,
  version text not null,
  accepted_at timestamptz not null default now()
);

create table cusis.conversations (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null references auth.users(id) on delete cascade,
  unique (owner_id, id)
);

create table cusis.planner_state (
  owner_id uuid primary key references auth.users(id) on delete cascade,
  revision bigint not null default 0,
  profile jsonb check (jsonb_typeof(profile) = 'object'),
  constraints jsonb check (jsonb_typeof(constraints) = 'object')
);

create table cusis.turns (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null,
  conversation_id uuid not null,
  request_id uuid not null,
  snapshot_id uuid not null references cusis.snapshots(id),
  state_revision bigint not null,
  consent_version text not null,
  consent_accepted_at timestamptz not null,
  lease uuid not null default gen_random_uuid(),
  expires_at timestamptz not null,
  admission_day date not null,
  reserved_tokens integer not null check (reserved_tokens > 0),
  actual_tokens integer check (actual_tokens >= 0),
  status text not null default 'active' check (status in (
    'active', 'complete', 'approval_required', 'busy', 'cancelled', 'failed', 'expired'
  )),
  unique (conversation_id, request_id),
  foreign key (owner_id, conversation_id) references cusis.conversations(owner_id, id) on delete cascade
);

create unique index cusis_active_conversation on cusis.turns(conversation_id) where status = 'active';
create index cusis_turn_expiry on cusis.turns(expires_at) where status = 'active';
create index cusis_turn_budget on cusis.turns(owner_id, admission_day);
create index cusis_turn_snapshot on cusis.turns(snapshot_id);

create table cusis.write_proposals (
  id uuid primary key default gen_random_uuid(),
  turn_id uuid not null unique references cusis.turns(id) on delete cascade,
  tool text not null check (tool in ('update_profile', 'set_constraints', 'save_plan')),
  arguments jsonb not null check (jsonb_typeof(arguments) = 'object'),
  plan jsonb check ((tool = 'save_plan' and jsonb_typeof(plan) = 'object' and plan is not null)
    or (tool <> 'save_plan' and plan is null)),
  status text not null default 'pending' check (status in ('pending', 'applied', 'denied', 'stale')),
  expires_at timestamptz not null default now() + interval '15 minutes'
);

create table cusis.saved_plans (
  proposal_id uuid primary key references cusis.write_proposals(id) on delete cascade,
  created_at timestamptz not null default now()
);

alter table cusis.agent_consents enable row level security;
alter table cusis.conversations enable row level security;
alter table cusis.planner_state enable row level security;
alter table cusis.turns enable row level security;
alter table cusis.write_proposals enable row level security;
alter table cusis.saved_plans enable row level security;

revoke all on cusis.agent_consents, cusis.conversations, cusis.planner_state,
  cusis.turns, cusis.write_proposals, cusis.saved_plans from public, anon, authenticated, service_role;
grant select, insert, update, delete on cusis.agent_consents to service_role;
grant select, insert, delete on cusis.conversations to service_role;
grant select, insert, update on cusis.planner_state, cusis.turns, cusis.write_proposals to service_role;
grant select, insert on cusis.saved_plans to service_role;

create function cusis.set_agent_consent(p_owner uuid, p_version text, p_accepted boolean)
returns boolean language plpgsql security invoker set search_path = '' as $$
begin
  if p_accepted is null or p_version is null or length(trim(p_version)) = 0 then
    raise exception 'Invalid consent';
  end if;
  if p_accepted then
    insert into cusis.agent_consents as consent(owner_id, version, accepted_at)
      values (p_owner, p_version, clock_timestamp())
    on conflict (owner_id) do update set version = excluded.version, accepted_at = excluded.accepted_at
      where consent.version is distinct from excluded.version;
  else
    delete from cusis.agent_consents where owner_id = p_owner;
  end if;
  return p_accepted;
end;
$$;

-- The claim and reservation share one short transaction with a lock across owners.
-- Settlement takes the same lock so a concurrent claim sees a consistent budget.
create function cusis.claim_turn(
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

  if not exists (select 1 from cusis.conversations where id = p_conversation and owner_id = p_owner) then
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

-- A missing usage receipt retains the reservation. An expired worker cannot
-- publish an approval proposal or alter a replacement turn's state.
create function cusis.consume_tokens(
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
  select * into existing from cusis.turns where id = p_turn and lease = p_lease for update;
  if not found then raise exception 'Invalid turn lease'; end if;
  if existing.status = 'active' and existing.expires_at <= clock_timestamp() then
    update cusis.turns set status = 'expired' where id = existing.id returning * into existing;
  end if;
  if existing.status = 'active' then
    perform 1 from cusis.agent_consents where owner_id = existing.owner_id
      and version = existing.consent_version and accepted_at = existing.consent_accepted_at for share;
    if not found then
      p_status := 'cancelled';
      p_proposal := null;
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

create function cusis.decide_proposal(
  p_owner uuid, p_conversation uuid, p_proposal uuid, p_consent text, p_approved boolean
) returns text language plpgsql security invoker set search_path = '' as $$
declare
  proposal cusis.write_proposals%rowtype;
  original cusis.turns%rowtype;
  state cusis.planner_state%rowtype;
begin
  if p_approved is null then raise exception 'Missing decision'; end if;
  select p.* into proposal from cusis.write_proposals p
    join cusis.turns t on t.id = p.turn_id
    where p.id = p_proposal and t.owner_id = p_owner and t.conversation_id = p_conversation
    for update of p;
  if not found then return 'not_found'; end if;
  select * into strict original from cusis.turns where id = proposal.turn_id;
  perform 1 from cusis.agent_consents where owner_id = p_owner and version = p_consent
    and accepted_at = original.consent_accepted_at for share;
  if not found or original.consent_version <> p_consent then return 'consent_required'; end if;
  if proposal.status <> 'pending' then return proposal.status; end if;
  select * into strict state from cusis.planner_state where owner_id = p_owner for update;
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

revoke all on function cusis.claim_turn(uuid, uuid, uuid, text, integer, integer, integer, integer, boolean),
  cusis.consume_tokens(uuid, uuid, text, integer, jsonb),
  cusis.set_agent_consent(uuid, text, boolean),
  cusis.decide_proposal(uuid, uuid, uuid, text, boolean) from public, anon, authenticated;
grant execute on function cusis.claim_turn(uuid, uuid, uuid, text, integer, integer, integer, integer, boolean),
  cusis.consume_tokens(uuid, uuid, text, integer, jsonb),
  cusis.set_agent_consent(uuid, text, boolean),
  cusis.decide_proposal(uuid, uuid, uuid, text, boolean) to service_role;
