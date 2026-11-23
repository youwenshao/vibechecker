begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select no_plan();

insert into auth.users(id)
  values ('30000000-0000-4000-8000-000000000001'),('30000000-0000-4000-8000-000000000002');
insert into storage.objects(bucket_id,name,created_at) values
  ('lecture-audio','30000000-0000-4000-8000-000000000001/31000000-0000-4000-8000-000000000001.opus',now()),
  ('lecture-audio','30000000-0000-4000-8000-000000000001/31000000-0000-4000-8000-000000000002.opus',now()),
  ('lecture-audio','30000000-0000-4000-8000-000000000002/31000000-0000-4000-8000-000000000003.opus',now()-interval '24 hours');
select set_config('vibe.media_fixture',
  jsonb_build_object('v',1,'wrapped',repeat('A',80),'ciphertext',repeat('B',40))::text,true);

select ok(not (select public from storage.buckets where id='lecture-audio'),'lecture bucket is private');
select ok(not has_table_privilege('authenticated','pgmq.q_transcription_jobs','select'),'queue content is server-only');
select ok(not has_schema_privilege('authenticated','private','usage'),'encrypted transcripts are private');
select ok(not has_function_privilege('authenticated','public.enqueue_transcription(uuid,uuid,integer,integer,jsonb)','execute'),'signed service owns admission');

set local role service_role;
select is(public.enqueue_transcription('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001',40,60,
  current_setting('vibe.media_fixture')::jsonb),'queued','signed upload enters queue');
select is(public.enqueue_transcription('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001',40,60,
  current_setting('vibe.media_fixture')::jsonb),'exists','admission retry is idempotent');
select is(public.enqueue_transcription('31000000-0000-4000-8000-000000000002','30000000-0000-4000-8000-000000000001',40,60,
  current_setting('vibe.media_fixture')::jsonb),'quota_exceeded','quota rejects a distinct second job');
select is(public.enqueue_transcription('31000000-0000-4000-8000-000000000003','30000000-0000-4000-8000-000000000002',40,60,
  current_setting('vibe.media_fixture')::jsonb),'audio_missing','expired audio cannot enter the queue');
select is(public.enqueue_transcription('31000000-0000-4000-8000-000000000004','30000000-0000-4000-8000-000000000002',40,60,
  '{"glossary":["cleartext fixture"]}'::jsonb),'invalid_request','plaintext queue payload rejected');
select is((select sum(audio_seconds) from public.audio_quota_usage),40::numeric,'only successful admission is metered');
select is((select count(*) from pgmq.q_transcription_jobs),1::bigint,'one encrypted message');

insert into private.transcripts(job_id,owner_id,envelope)
  values('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001',
    current_setting('vibe.media_fixture')::jsonb);
select is(public.read_media_transcript('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000002'),
  null::jsonb,'wrong owner cannot read the envelope');
select is(public.read_media_transcript('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001'),
  current_setting('vibe.media_fixture')::jsonb,'own envelope can be read by the service');
select ok(public.renew_media_transcript('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001')>now(),
  'active transcript can be renewed');
update public.media_jobs set status='complete' where id='31000000-0000-4000-8000-000000000001';

set local role authenticated;
set local request.jwt.claim.sub='30000000-0000-4000-8000-000000000002';
select is((select count(*) from public.media_jobs),0::bigint,'foreign media job is hidden');
select is((select count(*) from storage.objects where bucket_id='lecture-audio'),1::bigint,'storage reads are owner-scoped');
delete from public.media_jobs where id='31000000-0000-4000-8000-000000000001';
reset role;
select ok(exists(select from public.media_jobs where id='31000000-0000-4000-8000-000000000001'),'foreign delete did nothing');
select set_eq(
  'select * from private.lecture_audio_removal_candidates()',
  $$values ('30000000-0000-4000-8000-000000000001/31000000-0000-4000-8000-000000000001.opus'::text),
           ('30000000-0000-4000-8000-000000000002/31000000-0000-4000-8000-000000000003.opus')$$,
  'the audio sweep finds finished and expired uploads');
select ok(exists(select from cron.job where jobname='vibechecker-lecture-audio-retention' and active),
  'the audio sweep is scheduled');

update private.transcripts set expires_at=now() where job_id='31000000-0000-4000-8000-000000000001';
select is(public.read_media_transcript('31000000-0000-4000-8000-000000000001','30000000-0000-4000-8000-000000000001'),
  null::jsonb,'expired transcripts are inaccessible before the database sweep');
do $$ declare command text; begin
  select job.command into command from cron.job job where jobname='vibechecker-lecture-library-retention';
  execute command;
end $$;
select ok(not exists(select from private.transcripts),'expired transcript removed');

insert into public.media_jobs(id,owner_id,audio_seconds)
  values('31000000-0000-4000-8000-000000000005','30000000-0000-4000-8000-000000000001',10);
insert into private.transcripts(job_id,owner_id,envelope)
  values('31000000-0000-4000-8000-000000000005','30000000-0000-4000-8000-000000000001',
    current_setting('vibe.media_fixture')::jsonb);
delete from auth.users where id='30000000-0000-4000-8000-000000000001';
select ok(not exists(select from private.transcripts),'account deletion cascades to the transcript');
select ok(not exists(select from public.audio_quota_usage),'account deletion cascades to audio quota');
select * from finish();
rollback;
