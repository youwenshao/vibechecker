-- Phase 0 overhaul: RBAC, alpha cohort invites, immutable admin audit log,
-- runtime feature flags, privacy-safe demand feedback, and unlimited quota bypass.

alter table public.profiles
  add column role text not null default 'user' check (role in ('user', 'operator', 'admin')),
  add column plan_tier text not null default 'free' check (plan_tier in ('free', 'pro', 'unlimited')),
  add column unlimited_access boolean not null default false,
  add column unlimited_expires_at timestamptz,
  add column updated_at timestamptz not null default now();

-- Ensure authenticated users can still only SELECT their own profile (never self-promote).
revoke insert, update, delete on public.profiles from public, anon, authenticated;
grant select, insert, update, delete on public.profiles to service_role;

create table public.app_config (
  key text primary key,
  value jsonb not null,
  description text not null default '',
  updated_at timestamptz not null default now(),
  updated_by uuid references auth.users(id) on delete set null
);
alter table public.app_config enable row level security;
revoke all on public.app_config from public, anon, authenticated;
grant select, insert, update, delete on public.app_config to service_role;

insert into public.app_config (key, value, description) values
  ('coach_enabled', 'true'::jsonb, 'Enable opt-in Rhetorical Linter / Inline Coach API'),
  ('spaceship_enabled', 'true'::jsonb, 'Enable Spaceship Guided Writing Studio'),
  ('lecture_preview_enabled', 'true'::jsonb, 'Show Lecture & Brainrot Studio workspace preview'),
  ('autocusis_preview_enabled', 'true'::jsonb, 'Show AutoCUSIS workspace preview'),
  ('quotas', '{"anon_quick":10,"anon_deep":3,"member_quick":30,"member_deep":10,"member_coach":20,"member_spaceship":30}'::jsonb, 'Daily quota limits per subject')
on conflict (key) do nothing;

create table public.feature_feedback (
  id uuid primary key default gen_random_uuid(),
  feature_key text not null check (feature_key in (
    'lecture_notes',
    'brainrot_video',
    'autocusis',
    'spaceship_studio',
    'rhetorical_coach',
    'semester_pass',
    'pro_monthly'
  )),
  user_id uuid references auth.users(id) on delete set null,
  device_hash text not null,
  voter_key text not null generated always as (coalesce('u:' || user_id::text, 'd:' || device_hash)) stored,
  vote text not null check (vote in ('interested', 'would_pay')),
  tier_choice text,
  created_at timestamptz not null default now(),
  unique (feature_key, voter_key)
);
alter table public.feature_feedback enable row level security;
revoke all on public.feature_feedback from public, anon, authenticated;
grant select, insert, update, delete on public.feature_feedback to service_role;

create table public.alpha_invites (
  code text primary key check (code ~ '^[A-Z0-9_-]{4,40}$'),
  label text not null default '',
  grants_tier text not null default 'unlimited' check (grants_tier in ('pro', 'unlimited')),
  grants_unlimited_days int not null default 30 check (grants_unlimited_days between 1 and 365),
  max_uses int not null default 25 check (max_uses between 1 and 1000),
  uses int not null default 0 check (uses >= 0),
  expires_at timestamptz,
  revoked boolean not null default false,
  created_by uuid references auth.users(id) on delete set null,
  created_at timestamptz not null default now()
);
alter table public.alpha_invites enable row level security;
revoke all on public.alpha_invites from public, anon, authenticated;
grant select, insert, update, delete on public.alpha_invites to service_role;

create table public.alpha_invite_redemptions (
  code text not null references public.alpha_invites(code) on delete cascade,
  user_id uuid not null references auth.users(id) on delete cascade,
  redeemed_at timestamptz not null default now(),
  primary key (code, user_id)
);
alter table public.alpha_invite_redemptions enable row level security;
revoke all on public.alpha_invite_redemptions from public, anon, authenticated;
grant select, insert, delete on public.alpha_invite_redemptions to service_role;

-- Append-only audit log for role, unlimited-access, invite, and config changes.
create table public.admin_audit_log (
  id bigint generated always as identity primary key,
  actor_id uuid references auth.users(id) on delete set null,
  action text not null,
  target_id text,
  metadata jsonb not null default '{}'::jsonb,
  created_at timestamptz not null default now()
);
alter table public.admin_audit_log enable row level security;
revoke all on public.admin_audit_log from public, anon, authenticated;
revoke all on sequence public.admin_audit_log_id_seq from public, anon, authenticated;
grant select, insert on public.admin_audit_log to service_role;
grant usage on sequence public.admin_audit_log_id_seq to service_role;

create function public.get_viewer_entitlement(p_user uuid) returns jsonb
language sql stable set search_path = '' as $$
  select coalesce(
    (
      select jsonb_build_object(
        'role', p.role,
        'plan_tier', p.plan_tier,
        'unlimited_access', p.unlimited_access,
        'unlimited_expires_at', p.unlimited_expires_at,
        'effective_unlimited', (
          p.role in ('admin', 'operator')
          or (
            (p.unlimited_access or p.plan_tier = 'unlimited')
            and (p.unlimited_expires_at is null or p.unlimited_expires_at > now())
          )
        )
      )
      from public.profiles p
      where p.id = p_user
    ),
    jsonb_build_object(
      'role', 'user',
      'plan_tier', 'free',
      'unlimited_access', false,
      'unlimited_expires_at', null,
      'effective_unlimited', false
    )
  );
$$;

create function public.public_flags() returns jsonb
language sql stable set search_path = '' as $$
  select coalesce(jsonb_object_agg(key, value), '{}'::jsonb)
  from public.app_config;
$$;

-- Extended quota check supporting unlimited bypass plus coach & spaceship modes.
create function public.check_quota(
  p_device text,
  p_address text,
  p_mode text,
  p_member boolean,
  p_unlimited boolean
) returns boolean
language plpgsql set search_path = '' as $$
declare
  today date := (now() at time zone 'Asia/Hong_Kong')::date;
  device_key text;
  address_key text;
  device_cap int;
  address_cap int;
  n int;
begin
  if p_unlimited then
    return true;
  end if;
  case p_mode
    when 'quick' then
      device_key := 'd:' || p_device;
      address_key := 'a:' || p_address;
      address_cap := 300;
      device_cap := case when p_member then 30 else 10 end;
    when 'deep' then
      device_key := 'deep:' || p_device;
      address_key := 'a:deep:' || p_address;
      address_cap := 60;
      device_cap := case when p_member then 10 else 3 end;
    when 'coach' then
      device_key := 'coach:' || p_device;
      address_key := 'a:coach:' || p_address;
      address_cap := 120;
      device_cap := case when p_member then 20 else 5 end;
    when 'spaceship' then
      device_key := 'ship:' || p_device;
      address_key := 'a:ship:' || p_address;
      address_cap := 150;
      device_cap := case when p_member then 30 else 5 end;
    else
      raise exception 'Unknown mode';
  end case;

  insert into public.quota_usage(subject, day) values (address_key, today) on conflict do nothing;
  select used into n from public.quota_usage where subject = address_key and day = today for update;
  if n >= address_cap then return false; end if;

  insert into public.quota_usage(subject, day) values (device_key, today) on conflict do nothing;
  select used into n from public.quota_usage where subject = device_key and day = today for update;
  if n >= device_cap then return false; end if;

  update public.quota_usage
  set used = used + 1
  where day = today and subject in (address_key, device_key);
  return true;
end $$;

create function public.feature_feedback_summary() returns jsonb
language sql stable set search_path = '' as $$
  select coalesce(
    jsonb_object_agg(feature_key, jsonb_build_object(
      'interested', interested_count,
      'would_pay', would_pay_count
    )),
    '{}'::jsonb
  )
  from (
    select
      feature_key,
      count(*) filter (where vote = 'interested')::int as interested_count,
      count(*) filter (where vote = 'would_pay')::int as would_pay_count
    from public.feature_feedback
    group by feature_key
  ) summary;
$$;

create function public.record_feature_feedback(
  p_feature_key text,
  p_user_id uuid,
  p_device_hash text,
  p_vote text,
  p_tier_choice text default null
) returns jsonb
language plpgsql set search_path = '' as $$
begin
  insert into public.feature_feedback (feature_key, user_id, device_hash, vote, tier_choice)
  values (p_feature_key, p_user_id, p_device_hash, p_vote, p_tier_choice)
  on conflict (feature_key, voter_key) do update
    set vote = excluded.vote,
        tier_choice = coalesce(excluded.tier_choice, public.feature_feedback.tier_choice),
        created_at = now();

  return (
    select jsonb_build_object(
      'feature_key', p_feature_key,
      'interested', count(*) filter (where vote = 'interested')::int,
      'would_pay', count(*) filter (where vote = 'would_pay')::int
    )
    from public.feature_feedback
    where feature_key = p_feature_key
  );
end $$;

create function public.redeem_alpha_invite(p_code text, p_user_id uuid) returns jsonb
language plpgsql set search_path = '' as $$
declare
  norm_code text := upper(trim(coalesce(p_code, '')));
  inv public.alpha_invites%rowtype;
  new_expiry timestamptz;
begin
  if p_user_id is null then
    return jsonb_build_object('ok', false, 'reason', 'auth_required');
  end if;

  select * into inv from public.alpha_invites where code = norm_code for update;
  if not found or inv.revoked then
    return jsonb_build_object('ok', false, 'reason', 'invalid');
  end if;
  if inv.expires_at is not null and inv.expires_at <= now() then
    return jsonb_build_object('ok', false, 'reason', 'expired');
  end if;
  if inv.uses >= inv.max_uses then
    return jsonb_build_object('ok', false, 'reason', 'exhausted');
  end if;
  if exists (
    select 1 from public.alpha_invite_redemptions
    where code = norm_code and user_id = p_user_id
  ) then
    return jsonb_build_object('ok', false, 'reason', 'already_redeemed');
  end if;

  insert into public.alpha_invite_redemptions (code, user_id) values (norm_code, p_user_id);
  update public.alpha_invites set uses = uses + 1 where code = norm_code;

  update public.profiles
  set
    plan_tier = inv.grants_tier,
    unlimited_access = true,
    unlimited_expires_at = greatest(coalesce(unlimited_expires_at, now()), now()) + make_interval(days => inv.grants_unlimited_days),
    updated_at = now()
  where id = p_user_id
  returning unlimited_expires_at into new_expiry;

  insert into public.admin_audit_log (actor_id, action, target_id, metadata)
  values (p_user_id, 'redeem_invite', norm_code, jsonb_build_object('plan_tier', inv.grants_tier, 'expires_at', new_expiry));

  return jsonb_build_object('ok', true, 'plan_tier', inv.grants_tier, 'unlimited_expires_at', new_expiry);
end $$;

create function public.admin_lookup_user(p_email text) returns jsonb
language sql stable security definer set search_path = '' as $$
  select jsonb_build_object(
    'id', u.id,
    'email', u.email,
    'created_at', u.created_at,
    'last_sign_in_at', u.last_sign_in_at,
    'role', p.role,
    'plan_tier', p.plan_tier,
    'unlimited_access', p.unlimited_access,
    'unlimited_expires_at', p.unlimited_expires_at
  )
  from auth.users u
  join public.profiles p on p.id = u.id
  where lower(u.email) = lower(trim(p_email))
  limit 1;
$$;

create function public.admin_update_profile(
  p_actor uuid,
  p_target uuid,
  p_role text,
  p_plan_tier text,
  p_unlimited boolean,
  p_unlimited_expires_at timestamptz default null
) returns jsonb
language plpgsql set search_path = '' as $$
declare
  actor_role text;
  target_row public.profiles%rowtype;
  admin_count int;
  next_role text;
begin
  select role into actor_role from public.profiles where id = p_actor;
  if actor_role not in ('admin', 'operator') then
    raise exception 'Forbidden';
  end if;

  select * into target_row from public.profiles where id = p_target for update;
  if not found then
    raise exception 'User not found';
  end if;

  next_role := coalesce(p_role, target_row.role);

  if actor_role = 'operator' then
    if target_row.role = 'admin' then
      raise exception 'Operators cannot modify admins';
    end if;
    if next_role <> target_row.role then
      raise exception 'Operators cannot change roles';
    end if;
  end if;

  if target_row.role = 'admin' and next_role <> 'admin' then
    select count(*) into admin_count from public.profiles where role = 'admin';
    if admin_count <= 1 then
      raise exception 'Cannot demote the last admin';
    end if;
  end if;

  update public.profiles
  set
    role = next_role,
    plan_tier = coalesce(p_plan_tier, target_row.plan_tier),
    unlimited_access = coalesce(p_unlimited, target_row.unlimited_access),
    unlimited_expires_at = case
      when coalesce(p_unlimited, target_row.unlimited_access) then p_unlimited_expires_at
      else null
    end,
    updated_at = now()
  where id = p_target
  returning * into target_row;

  insert into public.admin_audit_log (actor_id, action, target_id, metadata)
  values (
    p_actor,
    'update_profile',
    p_target::text,
    jsonb_build_object(
      'role', target_row.role,
      'plan_tier', target_row.plan_tier,
      'unlimited_access', target_row.unlimited_access,
      'unlimited_expires_at', target_row.unlimited_expires_at
    )
  );

  return jsonb_build_object(
    'id', target_row.id,
    'role', target_row.role,
    'plan_tier', target_row.plan_tier,
    'unlimited_access', target_row.unlimited_access,
    'unlimited_expires_at', target_row.unlimited_expires_at
  );
end $$;

create function public.admin_upsert_config(
  p_actor uuid,
  p_key text,
  p_value jsonb,
  p_description text default null
) returns jsonb
language plpgsql set search_path = '' as $$
declare
  actor_role text;
begin
  select role into actor_role from public.profiles where id = p_actor;
  if actor_role <> 'admin' then
    raise exception 'Admin role required';
  end if;

  insert into public.app_config (key, value, description, updated_at, updated_by)
  values (p_key, p_value, coalesce(p_description, ''), now(), p_actor)
  on conflict (key) do update
    set value = excluded.value,
        description = coalesce(nullif(excluded.description, ''), public.app_config.description),
        updated_at = now(),
        updated_by = p_actor;

  insert into public.admin_audit_log (actor_id, action, target_id, metadata)
  values (p_actor, 'upsert_config', p_key, jsonb_build_object('value', p_value));

  return jsonb_build_object('key', p_key, 'value', p_value);
end $$;

create function public.admin_create_invite(
  p_actor uuid,
  p_code text,
  p_label text default '',
  p_max_uses int default 25,
  p_unlimited_days int default 30,
  p_expires_at timestamptz default null
) returns jsonb
language plpgsql set search_path = '' as $$
declare
  actor_role text;
  norm_code text := upper(trim(coalesce(p_code, '')));
  inv public.alpha_invites%rowtype;
begin
  select role into actor_role from public.profiles where id = p_actor;
  if actor_role not in ('admin', 'operator') then
    raise exception 'Staff role required';
  end if;

  insert into public.alpha_invites (code, label, grants_tier, grants_unlimited_days, max_uses, expires_at, created_by)
  values (norm_code, coalesce(p_label, ''), 'unlimited', p_unlimited_days, p_max_uses, p_expires_at, p_actor)
  returning * into inv;

  insert into public.admin_audit_log (actor_id, action, target_id, metadata)
  values (p_actor, 'create_invite', inv.code, jsonb_build_object('max_uses', inv.max_uses, 'days', inv.grants_unlimited_days));

  return to_jsonb(inv);
end $$;

create function public.admin_revoke_invite(p_actor uuid, p_code text) returns jsonb
language plpgsql set search_path = '' as $$
declare
  actor_role text;
  norm_code text := upper(trim(coalesce(p_code, '')));
begin
  select role into actor_role from public.profiles where id = p_actor;
  if actor_role not in ('admin', 'operator') then
    raise exception 'Staff role required';
  end if;

  update public.alpha_invites set revoked = true where code = norm_code;
  if not found then
    raise exception 'Invite not found';
  end if;

  insert into public.admin_audit_log (actor_id, action, target_id)
  values (p_actor, 'revoke_invite', norm_code);

  return jsonb_build_object('code', norm_code, 'revoked', true);
end $$;

create function public.admin_overview() returns jsonb
language sql stable set search_path = '' as $$
  select jsonb_build_object(
    'engine', (select to_jsonb(e) from public.engine_status e where e.id = 'primary'),
    'checks_24h', jsonb_build_object(
      'quick', (select count(*)::int from public.checks where mode = 'quick' and expires_at > now() + interval '29 days'),
      'deep', (select count(*)::int from public.checks where mode = 'deep' and expires_at > now() + interval '29 days')
    ),
    'checks_7d', jsonb_build_object(
      'quick', (select count(*)::int from public.checks where mode = 'quick' and expires_at > now() + interval '23 days'),
      'deep', (select count(*)::int from public.checks where mode = 'deep' and expires_at > now() + interval '23 days')
    ),
    'config', (select coalesce(jsonb_agg(c order by c.key), '[]'::jsonb) from public.app_config c),
    'feedback', public.feature_feedback_summary(),
    'invites', (select coalesce(jsonb_agg(i order by i.created_at desc), '[]'::jsonb) from public.alpha_invites i),
    'audit_log', (
      select coalesce(jsonb_agg(a order by a.id desc), '[]'::jsonb)
      from (select * from public.admin_audit_log order by id desc limit 25) a
    )
  );
$$;

revoke all on function
  public.get_viewer_entitlement(uuid),
  public.public_flags(),
  public.check_quota(text, text, text, boolean, boolean),
  public.feature_feedback_summary(),
  public.record_feature_feedback(text, uuid, text, text, text),
  public.redeem_alpha_invite(text, uuid),
  public.admin_lookup_user(text),
  public.admin_update_profile(uuid, uuid, text, text, boolean, timestamptz),
  public.admin_upsert_config(uuid, text, jsonb, text),
  public.admin_create_invite(uuid, text, text, int, int, timestamptz),
  public.admin_revoke_invite(uuid, text),
  public.admin_overview()
from public, anon, authenticated;

grant execute on function
  public.get_viewer_entitlement(uuid),
  public.public_flags(),
  public.check_quota(text, text, text, boolean, boolean),
  public.feature_feedback_summary(),
  public.record_feature_feedback(text, uuid, text, text, text),
  public.redeem_alpha_invite(text, uuid),
  public.admin_lookup_user(text),
  public.admin_update_profile(uuid, uuid, text, text, boolean, timestamptz),
  public.admin_upsert_config(uuid, text, jsonb, text),
  public.admin_create_invite(uuid, text, text, int, int, timestamptz),
  public.admin_revoke_invite(uuid, text),
  public.admin_overview()
to service_role;
