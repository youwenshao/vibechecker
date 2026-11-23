begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select no_plan();

insert into auth.users(id) values ('40000000-0000-4000-8000-000000000001');
insert into storage.objects(bucket_id,name) values (
  'lecture-audio','40000000-0000-4000-8000-000000000001/41000000-0000-4000-8000-000000000001.opus'
);
select set_config('test.media_job','41000000-0000-4000-8000-000000000001',true);
select set_config('test.media_owner','40000000-0000-4000-8000-000000000001',true);
select set_config('test.request_box',jsonb_build_object('v',1,'wrapped',repeat('C',80),'ciphertext',repeat('D',40))::text,true);
select set_config('test.result_box',jsonb_build_object('v',1,'wrapped',repeat('E',80),'ciphertext',repeat('F',40))::text,true);

select ok(not has_function_privilege('authenticated','public.claim_transcription()','execute'),'workers alone can claim jobs');
select ok(not has_function_privilege('anon','public.transcription_queue_ready()','execute'),'queue readiness is server-only');
select ok(not has_function_privilege('authenticated','public.finish_transcription(bigint,integer,uuid,jsonb,text,text,text)','execute'),'workers alone can commit a result');

set local role service_role;
select is(public.enqueue_transcription(current_setting('test.media_job')::uuid,current_setting('test.media_owner')::uuid,
  120,120,current_setting('test.request_box')::jsonb),'queued','request is admitted');
select ok(public.transcription_queue_ready(),'an unleased job is ready');
select set_config('test.first_claim',public.claim_transcription()::text,true);
select is(current_setting('test.first_claim')::jsonb->'envelope',current_setting('test.request_box')::jsonb,'claim returns the encrypted request');
select ok((current_setting('test.first_claim')::jsonb->>'audio_deadline')::timestamptz>now(),'claim supplies the audio deadline');
select ok(not public.transcription_queue_ready(),'a leased job is hidden from the dispatcher');
select is(public.claim_transcription(),null::jsonb,'a second worker cannot claim the active job');
select set_config('test.message',current_setting('test.first_claim')::jsonb->>'message_id',true);
select set_config('test.attempt_1',current_setting('test.first_claim')::jsonb->>'attempt',true);
select ok(public.checkpoint_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_1')::integer,
  current_setting('test.media_job')::uuid,'transcribing',false,30),'active lease can record progress');
select ok(public.checkpoint_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_1')::integer,
  current_setting('test.media_job')::uuid),'heartbeat renews the lease');
select is((select progress from public.media_jobs),30,'heartbeat preserves stage progress');

select ok(public.checkpoint_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_1')::integer,
  current_setting('test.media_job')::uuid,null,true),'off-peak worker can defer to Modal');
select is((select status from public.media_jobs),'queued','deferred job returns to queued');
select ok(not public.finish_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_1')::integer,
  current_setting('test.media_job')::uuid,current_setting('test.result_box')::jsonb,'scribe-v3','asr-v0',null),'deferred worker cannot finish');
select is((select count(*) from pgmq.q_transcription_jobs),1::bigint,'late deferred worker leaves the message intact');

update pgmq.q_transcription_jobs set vt=clock_timestamp()-interval '1 second';
select set_config('test.second_claim',public.claim_transcription()::text,true);
select set_config('test.attempt_2',current_setting('test.second_claim')::jsonb->>'attempt',true);
select ok(current_setting('test.attempt_2')::int>current_setting('test.attempt_1')::int,'reclaim increments the lease token');
select ok(not public.checkpoint_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_1')::integer,
  current_setting('test.media_job')::uuid,'translating'),'stale worker cannot update a reclaimed job');
select ok(not public.finish_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_2')::integer,
  current_setting('test.media_job')::uuid,'{"text":"plaintext fixture"}','scribe-v3','asr-v0',null),'completion rejects plaintext');
select ok(public.finish_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_2')::integer,
  current_setting('test.media_job')::uuid,current_setting('test.result_box')::jsonb,'assemblyai-stt-3.7','asr-v0',null),'lease owner commits once');
select ok(not public.finish_transcription(current_setting('test.message')::bigint,current_setting('test.attempt_2')::integer,
  current_setting('test.media_job')::uuid,current_setting('test.result_box')::jsonb,'assemblyai-stt-3.7','asr-v0',null),'replayed completion is fenced out');
select is((select count(*) from pgmq.q_transcription_jobs),0::bigint,'completion acknowledges queue message');
select is((select provider from public.media_jobs),'assemblyai-stt-3.7','only selected provider metadata is recorded');
select is(public.read_media_transcript(current_setting('test.media_job')::uuid,current_setting('test.media_owner')::uuid),
  current_setting('test.result_box')::jsonb,'transcript and queue acknowledgement commit together');
reset role;
select is((select count(*) from private.lecture_audio_removal_candidates()),1::bigint,'terminal audio remains eligible for Storage sweep');

select * from finish();
rollback;
