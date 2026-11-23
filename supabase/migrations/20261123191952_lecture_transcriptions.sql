create extension if not exists pgmq;
create extension if not exists http with schema extensions;
create extension if not exists supabase_vault with schema vault;

insert into storage.buckets (id,name,public,file_size_limit,allowed_mime_types)
  values ('lecture-audio','lecture-audio',false,52428800,array['audio/ogg','audio/opus','application/ogg']);

-- Uploads require a signed upload URL. Authentication alone grants owner reads and deletes.
create policy "read own lecture audio" on storage.objects for select to authenticated
  using (bucket_id='lecture-audio' and (storage.foldername(name))[1]=(select auth.uid())::text);
create policy "delete own lecture audio" on storage.objects for delete to authenticated
  using (bucket_id='lecture-audio' and (storage.foldername(name))[1]=(select auth.uid())::text);
create index lecture_audio_cleanup_created_idx on storage.objects(created_at)
  where bucket_id='lecture-audio';

create table public.media_jobs (
  id uuid primary key,
  owner_id uuid not null references auth.users(id) on delete cascade,
  status text not null default 'queued' check (status in ('queued','processing','complete','failed')),
  stage text check (stage in ('transcribing','cleaning','summarizing','translating','saving')),
  progress integer check (progress between 0 and 100),
  error_code text check (error_code in ('audio_expired','audio_invalid','provider_unavailable','processing_failed')),
  provider text check (provider ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  engine_version text check (engine_version ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  audio_seconds integer not null check (audio_seconds between 1 and 10800),
  cost_usd numeric(12,6) check (cost_usd >= 0),
  created_at timestamptz not null default now(),
  unique (id,owner_id)
);
create index media_jobs_owner_idx on public.media_jobs(owner_id,created_at desc);
create index media_jobs_finished_path_idx on public.media_jobs((owner_id::text || '/' || id::text || '.opus'))
  where status in ('complete','failed');
alter table public.media_jobs enable row level security;
revoke all on public.media_jobs from public,anon,authenticated,service_role;
grant select,delete on public.media_jobs to authenticated;
grant select,insert,update,delete on public.media_jobs to service_role;
create policy "read own media jobs" on public.media_jobs for select to authenticated
  using (owner_id=(select auth.uid()));
create policy "delete own media jobs" on public.media_jobs for delete to authenticated
  using (owner_id=(select auth.uid()));

create function private.is_media_envelope(value jsonb) returns boolean
language sql immutable set search_path='' as $$
  select jsonb_typeof(value)='object'
    and value-array['v','wrapped','ciphertext']='{}'::jsonb
    and value->'v'='1'::jsonb
    and jsonb_typeof(value->'wrapped')='string'
    and value->>'wrapped' ~ '^[A-Za-z0-9+/]{80}$'
    and jsonb_typeof(value->'ciphertext')='string'
    and value->>'ciphertext' ~ '^[A-Za-z0-9+/]{38,}={0,2}$'
$$;
revoke all on function private.is_media_envelope(jsonb) from public,anon,authenticated;
grant execute on function private.is_media_envelope(jsonb) to service_role;

create table private.transcripts (
  job_id uuid primary key,
  owner_id uuid not null,
  envelope jsonb not null check (private.is_media_envelope(envelope) is true),
  expires_at timestamptz not null default (now()+interval '180 days'),
  foreign key(job_id,owner_id) references public.media_jobs(id,owner_id) on delete cascade
);
create index transcripts_expiry_idx on private.transcripts(expires_at);
alter table private.transcripts enable row level security;
revoke all on private.transcripts from public,anon,authenticated,service_role;
grant select,insert,update,delete on private.transcripts to service_role;

create table public.audio_quota_usage (
  owner_id uuid not null references auth.users(id) on delete cascade,
  usage_month date not null,
  audio_seconds bigint not null check (audio_seconds > 0),
  primary key(owner_id,usage_month)
);
alter table public.audio_quota_usage enable row level security;
revoke all on public.audio_quota_usage from public,anon,authenticated,service_role;
grant select,insert,update,delete on public.audio_quota_usage to service_role;

select pgmq.create('transcription_jobs');
revoke all on pgmq.q_transcription_jobs,pgmq.a_transcription_jobs from public,anon,authenticated;
grant usage on schema pgmq to service_role;
grant select,insert,update,delete on pgmq.q_transcription_jobs to service_role;
grant usage,select on sequence pgmq.q_transcription_jobs_msg_id_seq to service_role;

create function public.enqueue_transcription(
  p_job uuid,p_owner uuid,p_audio_seconds integer,p_allowance_seconds integer,p_envelope jsonb
) returns text language plpgsql security invoker set search_path='' as $$
declare
  existing_owner uuid;
  reserved boolean;
  quota_month date := date_trunc('month',now() at time zone 'UTC')::date;
begin
  if p_job is null or p_owner is null or p_audio_seconds is null
      or p_audio_seconds not between 1 and 10800 or p_allowance_seconds is null
      or private.is_media_envelope(p_envelope) is not true then
    return 'invalid_request';
  end if;

  select owner_id into existing_owner from public.media_jobs where id=p_job;
  if found then
    return case when existing_owner=p_owner then 'exists' else 'job_conflict' end;
  end if;
  if p_audio_seconds>p_allowance_seconds then
    return 'quota_exceeded';
  end if;
  if not exists (
    select from storage.objects
    where bucket_id='lecture-audio' and name=p_owner::text || '/' || p_job::text || '.opus'
      and created_at>now()-interval '23 hours 50 minutes'
  ) then
    return 'audio_missing';
  end if;

  insert into public.media_jobs(id,owner_id,audio_seconds) values (p_job,p_owner,p_audio_seconds)
    on conflict(id) do nothing;
  if not found then
    select owner_id into existing_owner from public.media_jobs where id=p_job;
    return case when existing_owner=p_owner then 'exists' else 'job_conflict' end;
  end if;

  insert into public.audio_quota_usage(owner_id,usage_month,audio_seconds)
    values (p_owner,quota_month,p_audio_seconds)
    on conflict(owner_id,usage_month) do update
      set audio_seconds=audio_quota_usage.audio_seconds+excluded.audio_seconds
      where audio_quota_usage.audio_seconds<=p_allowance_seconds-p_audio_seconds
    returning true into reserved;
  if reserved is not true then
    delete from public.media_jobs where id=p_job;
    return 'quota_exceeded';
  end if;
  perform pgmq.send('transcription_jobs',jsonb_build_object('job_id',p_job,'envelope',p_envelope));
  return 'queued';
end
$$;

create function public.read_media_transcript(p_job uuid,p_owner uuid) returns jsonb
language sql stable security invoker set search_path='' as $$
  select envelope from private.transcripts
  where job_id=p_job and owner_id=p_owner and expires_at>now()
$$;

create function public.renew_media_transcript(p_job uuid,p_owner uuid) returns timestamptz
language sql security invoker set search_path='' as $$
  update private.transcripts set expires_at=now()+interval '180 days'
  where job_id=p_job and owner_id=p_owner and expires_at>now()
  returning expires_at
$$;

revoke all on function public.enqueue_transcription(uuid,uuid,integer,integer,jsonb),
  public.read_media_transcript(uuid,uuid),public.renew_media_transcript(uuid,uuid)
  from public,anon,authenticated,service_role;
grant execute on function public.enqueue_transcription(uuid,uuid,integer,integer,jsonb),
  public.read_media_transcript(uuid,uuid),public.renew_media_transcript(uuid,uuid) to service_role;

create function private.lecture_audio_removal_candidates() returns setof text
language sql stable security invoker set search_path='' as $$
  select o.name from storage.objects o
  where o.bucket_id='lecture-audio' and (
    o.created_at<=now()-interval '23 hours 50 minutes'
    or exists (
      select from public.media_jobs j where j.status in ('complete','failed')
        and o.name=j.owner_id::text || '/' || j.id::text || '.opus'
    )
  )
  order by o.created_at,o.name limit 500
$$;
revoke all on function private.lecture_audio_removal_candidates()
  from public,anon,authenticated,service_role;

create function private.sweep_lecture_audio() returns integer
language plpgsql security invoker set search_path='' as $$
declare
  paths text[];
  api_url text;
  api_key text;
  response_status integer;
  headers extensions.http_header[];
begin
  select decrypted_secret into api_url from vault.decrypted_secrets where name='vibechecker_media_storage_url';
  select decrypted_secret into api_key from vault.decrypted_secrets where name='vibechecker_media_storage_key';
  if api_url is null or api_key is null then
    return 0;
  end if;

  select array_agg(name) into paths from private.lecture_audio_removal_candidates() name;
  if paths is null then
    return 0;
  end if;

  headers := array[extensions.http_header('apikey',api_key)];
  if not starts_with(api_key,'sb_secret_') then
    headers := array_append(headers,extensions.http_header('Authorization','Bearer ' || api_key));
  end if;
  perform set_config('http.curlopt_timeout_msec','15000',true);
  -- Deleting storage.objects directly would leave the underlying audio behind.
  select status into response_status from extensions.http((
    'DELETE',rtrim(api_url,'/') || '/storage/v1/object/lecture-audio',headers,
    'application/json',jsonb_build_object('prefixes',paths)::text
  )::extensions.http_request);
  if response_status is null or response_status not between 200 and 299 then
    raise exception 'Lecture audio sweep failed with status %',response_status;
  end if;
  return cardinality(paths);
end
$$;
revoke all on function private.sweep_lecture_audio() from public,anon,authenticated,service_role;

select cron.schedule('vibechecker-lecture-audio-retention','* * * * *',$job$
  select private.sweep_lecture_audio();
$job$);
select cron.schedule('vibechecker-lecture-library-retention','31 * * * *',$job$
  delete from public.media_jobs where id in (
    select job_id from private.transcripts where expires_at<=now()
  );
  delete from public.audio_quota_usage
    where usage_month<(date_trunc('month',now() at time zone 'UTC')-interval '1 month')::date;
$job$);
