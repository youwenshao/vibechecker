begin;
create extension if not exists pgtap with schema extensions;
set local search_path=public,extensions;
select no_plan();

insert into auth.users(id) values ('50000000-0000-4000-8000-000000000001'),('50000000-0000-4000-8000-000000000002');
select set_config('test.owner','50000000-0000-4000-8000-000000000001',true);
select set_config('test.other','50000000-0000-4000-8000-000000000002',true);
select set_config('test.job','51000000-0000-4000-8000-000000000001',true);
select set_config('test.other_job','51000000-0000-4000-8000-000000000002',true);
select set_config('test.path',current_setting('test.owner') || '/' || current_setting('test.job'),true);
select set_config('test.box',jsonb_build_object('v',1,'wrapped',repeat('C',80),'ciphertext',repeat('D',40))::text,true);

select ok(not (select public from storage.buckets where id='study-videos'),'output bucket is private');
select ok(not has_function_privilege('authenticated','public.reserve_study_draft(uuid,uuid,integer)','execute'),'draft quota is server-only');
select ok(not has_function_privilege('anon','public.claim_study_video()','execute'),'only workers claim renders');
select ok(not has_function_privilege('anon','public.study_video_queue_ready_count(integer)','execute'),'anonymous clients cannot count renders');
select ok(not has_function_privilege('authenticated','public.study_video_queue_ready_count(integer)','execute'),'members cannot count other renders');

set local role service_role;
select is(public.study_video_queue_ready_count(2),0,'an empty queue has no ready renders');
select is(public.reserve_study_draft(current_setting('test.job')::uuid,current_setting('test.owner')::uuid,1),
  'reserved','first draft reserves quota');
select is(public.reserve_study_draft(current_setting('test.job')::uuid,current_setting('test.owner')::uuid,1),
  'draft_exists','replayed draft cannot bill twice');
select is(public.reserve_study_draft(current_setting('test.other_job')::uuid,current_setting('test.owner')::uuid,1),
  'quota_exceeded','second draft exceeds the report allowance');
select is(public.enqueue_study_video(current_setting('test.job')::uuid,current_setting('test.owner')::uuid,'tts-test',1,
  '{"storyboard":"plaintext cannot be persisted"}'::jsonb),'invalid_request','queue requires an encrypted envelope');
select is(public.enqueue_study_video(current_setting('test.job')::uuid,current_setting('test.owner')::uuid,'tts-test',1,
  current_setting('test.box')::jsonb),'queued','render has its own quota');
select is(public.enqueue_study_video(current_setting('test.job')::uuid,current_setting('test.owner')::uuid,'tts-test',1,
  current_setting('test.box')::jsonb),'exists','retry is idempotent');
select is(public.enqueue_study_video(current_setting('test.job')::uuid,current_setting('test.other')::uuid,'tts-test',1,
  current_setting('test.box')::jsonb),'job_conflict','job id cannot cross owners');
select is(public.enqueue_study_video(current_setting('test.other_job')::uuid,current_setting('test.owner')::uuid,'tts-test',1,
  current_setting('test.box')::jsonb),'quota_exceeded','excess render does not create a job');
select is((select count(*)::int from public.study_video_jobs),1,'rejected jobs have no metadata');
select ok(public.study_video_queue_ready(),'pending work is visible');
select is(public.study_video_queue_ready_count(2),1,'one ready render fits two worker slots');
select set_config('test.claim',public.claim_study_video()::text,true);
select is(current_setting('test.claim')::jsonb->'envelope',current_setting('test.box')::jsonb,'worker reads the encrypted request');
select is(current_setting('test.claim')::jsonb->>'release_version','tts-test','worker receives the frozen release');
select set_config('test.msg',current_setting('test.claim')::jsonb->>'message_id',true);
select ok(not public.study_video_queue_ready(),'live lease hides the job');
select is(public.study_video_queue_ready_count(2),0,'a leased message is excluded from the ready count');
select ok(public.checkpoint_study_video(current_setting('test.msg')::bigint,1,current_setting('test.job')::uuid,'animating',25),
  'active lease supplies progress');
select ok(public.checkpoint_study_video(current_setting('test.msg')::bigint,1,current_setting('test.job')::uuid),
  'heartbeat renews lease');
select is((select progress from public.study_video_jobs),25,'heartbeat preserves progress');
update pgmq.q_study_video_jobs set vt=clock_timestamp()-interval '1 second';
select is(public.claim_study_video()->>'attempt','2','expired job is reclaimed');
select ok(not public.checkpoint_study_video(current_setting('test.msg')::bigint,1,current_setting('test.job')::uuid),
  'stale lease cannot heartbeat');
insert into storage.objects(bucket_id,name,created_at) values ('study-videos',current_setting('test.path') || '/1.mp4',now()-interval '2 hours');
select ok(not public.finish_study_video(current_setting('test.msg')::bigint,1,current_setting('test.job')::uuid,8000,null),
  'stale attempt cannot publish an existing object');
select ok(not public.finish_study_video(current_setting('test.msg')::bigint,2,current_setting('test.job')::uuid,8000,null),
  'finish requires an uploaded object for this attempt');
insert into storage.objects(bucket_id,name,created_at) values ('study-videos',current_setting('test.path') || '/2.mp4',now()-interval '2 hours');
select ok(public.finish_study_video(current_setting('test.msg')::bigint,2,current_setting('test.job')::uuid,8000,null),
  'active attempt can publish exactly its own key');
select is((select object_key from public.study_video_jobs),current_setting('test.path') || '/2.mp4','only winning attempt is referenced');
select is((select count(*)::int from pgmq.q_study_video_jobs),0,'completion removes the encrypted request');
reset role;
select is((select count(*)::int from private.study_video_removal_candidates()),1,'sweep identifies the orphan and preserves the active result');

set local role authenticated;
select set_config('request.jwt.claim.sub',current_setting('test.other'),true);
select is((select count(*)::int from public.study_video_jobs),0,'another account cannot read the job');
with removed as (delete from public.study_video_jobs returning id)
select is((select count(*)::int from removed),0,
  'another account cannot delete the job');
select set_config('request.jwt.claim.sub',current_setting('test.owner'),true);
select is((select count(*)::int from public.study_video_jobs),1,'owner can read their metadata');
select is((select count(*)::int from storage.objects where bucket_id='study-videos'),0,'owner has no unsigned Storage access');
delete from public.study_video_jobs where id=current_setting('test.job')::uuid;
reset role;
select is((select count(*)::int from private.study_video_removal_candidates()),2,'owner deletion makes the output eligible for cleanup');
delete from auth.users where id=current_setting('test.owner')::uuid;
select is((select count(*)::int from private.study_drafts),0,'account deletion removes draft receipts');
select is((select count(*)::int from private.study_quota),0,'account deletion removes usage');

set local role service_role;
select is(public.enqueue_study_video(current_setting('test.other_job')::uuid,current_setting('test.other')::uuid,'tts-test',2,
  current_setting('test.box')::jsonb),'queued','first render is ready for another owner');
select is(public.enqueue_study_video('51000000-0000-4000-8000-000000000003',current_setting('test.other')::uuid,'tts-test',2,
  current_setting('test.box')::jsonb),'queued','second render is ready at the same time');
select is(public.study_video_queue_ready_count(2),2,'two ready renders fill two slots');
select is(public.study_video_queue_ready_count(1),1,'ready count stops at one requested slot');
select is(public.study_video_queue_ready_count(0),0,'zero slots returns an empty count');
select is(public.study_video_queue_ready_count(-1),0,'negative limits return an empty count');
reset role;

select * from finish();
rollback;
