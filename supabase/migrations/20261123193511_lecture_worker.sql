-- PGMQ's read count is the lease token. Refreshing visibility preserves it.
-- Every write fences on both the token and the current visibility deadline.
create function public.transcription_queue_ready() returns boolean
language sql stable security invoker set search_path='' as $$
  select exists (select from pgmq.q_transcription_jobs where vt<=statement_timestamp())
$$;

create function public.claim_transcription() returns jsonb
language plpgsql security invoker set search_path='' as $$
declare
  item record;
  job public.media_jobs%rowtype;
  upload_deadline timestamptz;
begin
  for attempt in 1..10 loop
    select * into item from pgmq.read('transcription_jobs',90,1);
    if not found then return null; end if;

    if pg_input_is_valid(item.message->>'job_id','uuid') is not true then
      perform pgmq.delete('transcription_jobs',item.msg_id);
      continue;
    end if;
    update public.media_jobs set status='processing',stage='transcribing',progress=null
      where id=(item.message->>'job_id')::uuid and status in ('queued','processing')
      returning * into job;
    if not found then
      perform pgmq.delete('transcription_jobs',item.msg_id);
      continue;
    end if;

    select created_at+interval '23 hours 50 minutes' into upload_deadline from storage.objects
      where bucket_id='lecture-audio'
        and name=job.owner_id::text || '/' || job.id::text || '.opus';
    return jsonb_build_object(
      'message_id',item.msg_id,'attempt',item.read_ct,
      'job_id',job.id,'owner_id',job.owner_id,'audio_seconds',job.audio_seconds,
      'audio_deadline',upload_deadline,'envelope',item.message->'envelope'
    );
  end loop;
  return null;
end
$$;

create function public.checkpoint_transcription(
  p_message bigint,p_attempt integer,p_job uuid,p_stage text default null,
  p_defer boolean default false,p_progress integer default null
) returns boolean language plpgsql security invoker set search_path='' as $$
begin
  perform from pgmq.q_transcription_jobs
    where msg_id=p_message and read_ct=p_attempt and message->>'job_id'=p_job::text
      and vt>clock_timestamp() for update;
  if not found then return false; end if;

  update public.media_jobs set status=case when p_defer then 'queued' else 'processing' end,
      stage=case when p_defer then null else coalesce(p_stage,stage) end,
      progress=case when p_defer or p_stage is not null then p_progress else progress end
    where id=p_job and status='processing';
  if not found then return false; end if;

  update pgmq.q_transcription_jobs
    set vt=clock_timestamp()+case when p_defer then interval '3 seconds' else interval '90 seconds' end
    where msg_id=p_message;
  return true;
end
$$;

create function public.finish_transcription(
  p_message bigint,p_attempt integer,p_job uuid,p_envelope jsonb,
  p_provider text,p_version text,p_error text
) returns boolean language plpgsql security invoker set search_path='' as $$
declare
  job_owner uuid;
begin
  if p_error is null and (
    private.is_media_envelope(p_envelope) is not true or p_provider is null or p_version is null
  ) then
    return false;
  end if;
  if p_error is not null and p_envelope is not null then return false; end if;

  perform from pgmq.q_transcription_jobs
    where msg_id=p_message and read_ct=p_attempt and message->>'job_id'=p_job::text
      and vt>clock_timestamp() for update;
  if not found then return false; end if;

  update public.media_jobs
    set status=case when p_error is null then 'complete' else 'failed' end,
      stage=null,progress=null,error_code=p_error,provider=p_provider,engine_version=p_version
    where id=p_job and status='processing' returning owner_id into job_owner;
  if not found then return false; end if;

  if p_error is null then
    insert into private.transcripts(job_id,owner_id,envelope) values (p_job,job_owner,p_envelope);
  end if;
  perform pgmq.delete('transcription_jobs',p_message);
  return true;
end
$$;

revoke all on function public.transcription_queue_ready(),public.claim_transcription(),
  public.checkpoint_transcription(bigint,integer,uuid,text,boolean,integer),
  public.finish_transcription(bigint,integer,uuid,jsonb,text,text,text)
  from public,anon,authenticated,service_role;
grant execute on function public.transcription_queue_ready(),public.claim_transcription(),
  public.checkpoint_transcription(bigint,integer,uuid,text,boolean,integer),
  public.finish_transcription(bigint,integer,uuid,jsonb,text,text,text) to service_role;

-- Owners can erase a queued job before any worker claims it. Sweep its encrypted
-- request on the next retention pass, including while the workers are disabled.
select cron.schedule('vibechecker-lecture-queue-retention','37 * * * *',$job$
  delete from pgmq.q_transcription_jobs q
    where not exists (
      select from public.media_jobs j where j.id=case
        when pg_input_is_valid(q.message->>'job_id','uuid') then (q.message->>'job_id')::uuid
      end
    );
$job$);
