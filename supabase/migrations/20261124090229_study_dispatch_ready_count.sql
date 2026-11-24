create function public.study_video_queue_ready_count(p_limit integer) returns integer
language sql stable security invoker set search_path='' as $$
  select count(*)::integer from (
    select 1 from pgmq.q_study_video_jobs
      where vt<=statement_timestamp()
      limit greatest(p_limit,0)
  ) visible
$$;

revoke all on function public.study_video_queue_ready_count(integer)
  from public,anon,authenticated,service_role;
grant execute on function public.study_video_queue_ready_count(integer) to service_role;
