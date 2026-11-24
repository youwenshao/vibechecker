begin;
insert into auth.users(id) values
  ('21690bea-eea5-49bf-aaf7-23fbc47f2952'), ('ffd88a45-45e7-4300-af9f-69bc52d2683a');
insert into cusis.conversations(id,owner_id,expires_at) values
  ('2a953443-742b-4dce-a1e9-326687dcb95c','21690bea-eea5-49bf-aaf7-23fbc47f2952',now() + interval '30 days'),
  ('9a53fb67-eabb-4768-b8a7-e4355b4a6fb0','ffd88a45-45e7-4300-af9f-69bc52d2683a',now() + interval '30 days'),
  ('8de4e425-d3ac-4c51-a4b5-1e0aef6d88f9','21690bea-eea5-49bf-aaf7-23fbc47f2952',now() - interval '2 days');

set local role authenticated;
select set_config('request.jwt.claim.sub','21690bea-eea5-49bf-aaf7-23fbc47f2952',true);
select set_config('request.jwt.claims','{"sub":"21690bea-eea5-49bf-aaf7-23fbc47f2952","role":"authenticated"}',true);
do $$
begin
  if (select array_agg(id) from cusis.conversations)
    is distinct from array['2a953443-742b-4dce-a1e9-326687dcb95c'::uuid] then
    raise exception 'Reader could see a foreign or expired conversation';
  end if;
  if has_table_privilege(current_user, 'cusis.encrypted_turns', 'select')
    or has_function_privilege(current_user, 'cusis.finish_private_turn(uuid,uuid,text,integer,jsonb,jsonb)', 'execute') then
    raise exception 'Encrypted history or settlement was exposed to a client role';
  end if;
end $$;
reset role;

set local role service_role;
do $$
declare
  owner uuid := '21690bea-eea5-49bf-aaf7-23fbc47f2952';
  chat uuid := '2a953443-742b-4dce-a1e9-326687dcb95c';
  request uuid := '8d24151a-d310-4e11-a74f-b5c0d41d10a5';
  accepted jsonb;
  result jsonb;
  turn uuid;
  lease uuid;
begin
  perform cusis.set_agent_consent(owner, 'fixture-v1', true);
  result := cusis.claim_turn(owner, '8de4e425-d3ac-4c51-a4b5-1e0aef6d88f9', request, 'fixture-v1', 30, 10, 100, 150, true);
  if result->>'reason' is distinct from 'forbidden' then raise exception 'Expired chat accepted a turn'; end if;

  accepted := cusis.claim_turn(owner, chat, request, 'fixture-v1', 30, 10, 100, 150, true);
  if accepted->>'kind' is distinct from 'accepted' then raise exception 'Could not claim test turn'; end if;
  turn := (accepted->>'turnId')::uuid;
  lease := (accepted->>'lease')::uuid;
  begin
    perform cusis.finish_private_turn(turn, lease, 'complete', 75, null, '[]');
    raise exception 'Invalid envelope was accepted';
  exception when check_violation then
    if (select status from cusis.turns where id = turn) is distinct from 'active' then
      raise exception 'Settled a turn without its encrypted history';
    end if;
  end;
  perform cusis.finish_private_turn(turn, lease, 'complete', 75, null, '{"version":1}');
  perform cusis.finish_private_turn(turn, lease, 'complete', 75, null, '{"version":1}');
  if (select count(*) from cusis.encrypted_turns where turn_id=turn) <> 1 then raise exception 'Retry duplicated history'; end if;
  perform cusis.delete_conversation_history(owner, chat);
  if exists (select 1 from cusis.encrypted_turns where turn_id=turn)
    or (select actual_tokens from cusis.turns where id=turn) is distinct from 75 then
    raise exception 'Deletion kept history or released the consumed quota';
  end if;
end $$;
reset role;

select command from cron.job where jobname='autocusis-history-retention' \gexec
do $$
begin
  if exists (select 1 from cusis.conversations where id='8de4e425-d3ac-4c51-a4b5-1e0aef6d88f9') then
    raise exception 'Retention did not remove the expired conversation';
  end if;
end $$;
rollback;
