insert into storage.buckets(id,name,public,file_size_limit,allowed_mime_types)
  values ('study-videos','study-videos',false,52428800,array['video/mp4']);

create table public.study_video_jobs (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  status text not null default 'queued' check (status in ('queued','processing','complete','failed')),
  stage text check (stage in ('narrating','animating','composing','signing','saving')),
  progress integer check (progress between 0 and 100),
  error_code text check (error_code in (
    'narration_unavailable','caption_timing_unavailable','narration_too_long',
    'animation_failed','composition_failed','signing_failed','render_failed'
  )),
  release_version text not null check (release_version ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  object_key text,
  duration_ms integer check (duration_ms between 1 and 90000),
  created_at timestamptz not null default now(),
  expires_at timestamptz not null default (now()+interval '30 days'),
  check ((status='complete')=(object_key is not null and duration_ms is not null)),
  check ((status='failed')=(error_code is not null))
);
create index study_video_jobs_owner_idx on public.study_video_jobs(owner_id,created_at desc,id desc);
create index study_video_jobs_expiry_idx on public.study_video_jobs(expires_at);
create unique index study_video_jobs_object_idx on public.study_video_jobs(object_key)
  where object_key is not null;
alter table public.study_video_jobs enable row level security;
revoke all on public.study_video_jobs from public,anon,authenticated,service_role;
grant select,delete on public.study_video_jobs to authenticated;
grant select,insert,update,delete on public.study_video_jobs to service_role;
create policy "read own study videos" on public.study_video_jobs for select to authenticated
  using (owner_id=(select auth.uid()));
create policy "delete own study videos" on public.study_video_jobs for delete to authenticated
  using (owner_id=(select auth.uid()));

create table private.study_drafts (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  created_at timestamptz not null default now()
);
create index study_drafts_expiry_idx on private.study_drafts(created_at);
create index study_drafts_owner_idx on private.study_drafts(owner_id);
create table private.study_quota (
  owner_id uuid not null references auth.users(id) on delete cascade,
  usage_month date not null,
  kind text not null check (kind in ('draft','render')),
  jobs integer not null check (jobs > 0),
  primary key(owner_id,usage_month,kind)
);
alter table private.study_drafts enable row level security;
alter table private.study_quota enable row level security;
revoke all on private.study_drafts,private.study_quota from public,anon,authenticated,service_role;
grant select,insert,update,delete on private.study_drafts,private.study_quota to service_role;

select pgmq.create('study_video_jobs');
revoke all on pgmq.q_study_video_jobs,pgmq.a_study_video_jobs from public,anon,authenticated;
grant usage on schema pgmq to service_role;
grant select,insert,update,delete on pgmq.q_study_video_jobs to service_role;
grant usage,select on sequence pgmq.q_study_video_jobs_msg_id_seq to service_role;

create function private.take_study_quota(p_owner uuid,p_kind text,p_allowance integer) returns boolean
language plpgsql security invoker set search_path='' as $$
begin
  if p_allowance is null or p_allowance<1 then return false; end if;
  insert into private.study_quota(owner_id,usage_month,kind,jobs)
    values (p_owner,date_trunc('month',now() at time zone 'UTC')::date,p_kind,1)
    on conflict(owner_id,usage_month,kind) do update
      set jobs=study_quota.jobs+1 where study_quota.jobs<p_allowance;
  return found;
end
$$;
revoke all on function private.take_study_quota(uuid,text,integer) from public,anon,authenticated,service_role;
grant execute on function private.take_study_quota(uuid,text,integer) to service_role;

create function public.reserve_study_draft(p_draft uuid,p_owner uuid,p_allowance integer) returns text
language plpgsql security invoker set search_path='' as $$
begin
  insert into private.study_drafts(id,owner_id) values (p_draft,p_owner)
    on conflict(id) do nothing;
  if not found then return 'draft_exists'; end if;
  if not private.take_study_quota(p_owner,'draft',p_allowance) then
    delete from private.study_drafts where id=p_draft;
    return 'quota_exceeded';
  end if;
  return 'reserved';
end
$$;

create function public.enqueue_study_video(
  p_job uuid,p_owner uuid,p_release text,p_allowance integer,p_envelope jsonb
) returns text language plpgsql security invoker set search_path='' as $$
begin
  if private.is_media_envelope(p_envelope) is not true then return 'invalid_request'; end if;
  insert into public.study_video_jobs(id,owner_id,release_version) values (p_job,p_owner,p_release)
    on conflict(id) do nothing;
  if not found then
    return case when exists (
      select from public.study_video_jobs where id=p_job and owner_id=p_owner
    ) then 'exists' else 'job_conflict' end;
  end if;
  if not private.take_study_quota(p_owner,'render',p_allowance) then
    delete from public.study_video_jobs where id=p_job;
    return 'quota_exceeded';
  end if;
  perform pgmq.send('study_video_jobs',jsonb_build_object('job_id',p_job,'envelope',p_envelope));
  return 'queued';
end
$$;

create function public.study_video_queue_ready() returns boolean
language sql stable security invoker set search_path='' as $$
  select exists (select from pgmq.q_study_video_jobs where vt<=statement_timestamp())
$$;

create function public.claim_study_video() returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
  item record;
  job public.study_video_jobs%rowtype;
begin
  for retry in 1..10 loop
    select * into item from pgmq.read('study_video_jobs',90,1);
    if not found then return null; end if;
    if pg_input_is_valid(item.message->>'job_id','uuid') then
      if item.read_ct>3 then
        update public.study_video_jobs set status='failed',stage=null,progress=null,error_code='render_failed'
          where id=(item.message->>'job_id')::uuid and status in ('queued','processing');
      else
        update public.study_video_jobs set status='processing',stage='narrating',progress=null
          where id=(item.message->>'job_id')::uuid and status in ('queued','processing') and expires_at>now()
          returning * into job;
        if found then return jsonb_build_object(
          'message_id',item.msg_id,'attempt',item.read_ct,'job_id',job.id,'owner_id',job.owner_id,
          'release_version',job.release_version,'envelope',item.message->'envelope'
        ); end if;
      end if;
    end if;
    perform pgmq.delete('study_video_jobs',item.msg_id);
  end loop;
  return null;
end
$$;

create function public.checkpoint_study_video(
  p_message bigint,p_attempt integer,p_job uuid,p_stage text default null,p_progress integer default null
) returns boolean language plpgsql security invoker set search_path='' as $$
begin
  perform from pgmq.q_study_video_jobs
    where msg_id=p_message and read_ct=p_attempt and message->>'job_id'=p_job::text
      and vt>clock_timestamp() for update;
  if not found then return false; end if;
  update public.study_video_jobs set stage=coalesce(p_stage,stage),
      progress=case when p_stage is null then progress else p_progress end
    where id=p_job and status='processing' and expires_at>now();
  if not found then return false; end if;
  update pgmq.q_study_video_jobs set vt=clock_timestamp()+interval '90 seconds' where msg_id=p_message;
  return true;
end
$$;

create function public.finish_study_video(
  p_message bigint,p_attempt integer,p_job uuid,p_duration integer,p_error text
) returns boolean language plpgsql security invoker set search_path='' as $$
declare
  job_owner uuid;
  path text;
begin
  perform from pgmq.q_study_video_jobs
    where msg_id=p_message and read_ct=p_attempt and message->>'job_id'=p_job::text
      and vt>clock_timestamp() for update;
  if not found then return false; end if;
  select owner_id into job_owner from public.study_video_jobs
    where id=p_job and status='processing' and expires_at>now() for update;
  if not found then return false; end if;
  if p_error is null then
    path := job_owner::text || '/' || p_job::text || '/' || p_attempt::text || '.mp4';
    if p_duration is null or not p_duration between 1 and 90000 or not exists (
      select from storage.objects where bucket_id='study-videos' and name=path
    ) then return false; end if;
  elsif p_duration is not null then return false;
  end if;
  update public.study_video_jobs
    set status=case when p_error is null then 'complete' else 'failed' end,
      stage=null,progress=null,error_code=p_error,object_key=path,duration_ms=p_duration,
      expires_at=now()+interval '30 days'
    where id=p_job;
  perform pgmq.delete('study_video_jobs',p_message);
  return true;
end
$$;

revoke all on function public.reserve_study_draft(uuid,uuid,integer),
  public.enqueue_study_video(uuid,uuid,text,integer,jsonb),public.study_video_queue_ready(),
  public.claim_study_video(),public.checkpoint_study_video(bigint,integer,uuid,text,integer),
  public.finish_study_video(bigint,integer,uuid,integer,text)
  from public,anon,authenticated,service_role;
grant execute on function public.reserve_study_draft(uuid,uuid,integer),
  public.enqueue_study_video(uuid,uuid,text,integer,jsonb),public.study_video_queue_ready(),
  public.claim_study_video(),public.checkpoint_study_video(bigint,integer,uuid,text,integer),
  public.finish_study_video(bigint,integer,uuid,integer,text) to service_role;

create index study_video_storage_cleanup_idx on storage.objects(created_at)
  where bucket_id='study-videos';
create function private.study_video_removal_candidates() returns setof text
language sql stable security invoker set search_path='' as $$
  select o.name from storage.objects o
    where o.bucket_id='study-videos' and o.created_at<now()-interval '1 hour'
      and not exists (select from public.study_video_jobs j where j.object_key=o.name and j.expires_at>now())
    order by o.created_at,o.name limit 500
$$;
revoke all on function private.study_video_removal_candidates() from public,anon,authenticated,service_role;

create function private.sweep_study_video_assets() returns integer
language plpgsql security invoker set search_path='' as $$
declare
  paths text[];
  api_url text;
  api_key text;
  response_status integer;
  headers extensions.http_header[];
begin
  select array_agg(name) into paths from private.study_video_removal_candidates() name;
  if paths is null then return 0; end if;
  select decrypted_secret into api_url from vault.decrypted_secrets where name='vibechecker_media_storage_url';
  select decrypted_secret into api_key from vault.decrypted_secrets where name='vibechecker_media_storage_key';
  if api_url is null or api_key is null then return 0; end if;
  headers := array[extensions.http_header('apikey',api_key)];
  if not starts_with(api_key,'sb_secret_') then
    headers := array_append(headers,extensions.http_header('Authorization','Bearer ' || api_key));
  end if;
  perform set_config('http.curlopt_timeout_msec','15000',true);
  select status into response_status from extensions.http((
    'DELETE',rtrim(api_url,'/') || '/storage/v1/object/study-videos',headers,
    'application/json',jsonb_build_object('prefixes',paths)::text
  )::extensions.http_request);
  if response_status is null or response_status not between 200 and 299 then
    raise exception 'Study video sweep failed with status %',response_status;
  end if;
  return cardinality(paths);
end
$$;
revoke all on function private.sweep_study_video_assets() from public,anon,authenticated,service_role;

select cron.schedule('vibechecker-study-video-retention','41 * * * *',$job$
  delete from public.study_video_jobs where expires_at<=now();
  delete from private.study_drafts where created_at<now()-interval '2 days';
  delete from private.study_quota
    where usage_month<(date_trunc('month',now() at time zone 'UTC')-interval '1 month')::date;
  delete from pgmq.q_study_video_jobs q where not exists (
    select from public.study_video_jobs j where j.id=case
      when pg_input_is_valid(q.message->>'job_id','uuid') then (q.message->>'job_id')::uuid
    end
  );
$job$);
select cron.schedule('vibechecker-study-assets-retention','*/10 * * * *',$job$
  select private.sweep_study_video_assets();
$job$);
