begin;
create extension if not exists pgtap with schema extensions;
set local search_path = public, extensions;
select no_plan();

insert into auth.users(id, email) values
  ('00000000-0000-4000-8000-000000000011', 'admin@vibechecker.test'),
  ('00000000-0000-4000-8000-000000000012', 'operator@vibechecker.test'),
  ('00000000-0000-4000-8000-000000000013', 'tester@vibechecker.test');

set local role service_role;

-- Bootstrap admin and operator via service_role (SQL update path).
update public.profiles set role = 'admin', plan_tier = 'unlimited', unlimited_access = true
where id = '00000000-0000-4000-8000-000000000011';
update public.profiles set role = 'operator'
where id = '00000000-0000-4000-8000-000000000012';

-- 1. Entitlements & unlimited quota bypass
select is(
  (public.get_viewer_entitlement('00000000-0000-4000-8000-000000000011')->>'effective_unlimited')::boolean,
  true,
  'admin gets effective_unlimited'
);
select is(
  (public.get_viewer_entitlement('00000000-0000-4000-8000-000000000013')->>'effective_unlimited')::boolean,
  false,
  'standard user starts free'
);
select ok(
  bool_and(public.check_quota('unlim-dev', 'unlim-ip', 'deep', true, true)),
  'unlimited flag bypasses 15 deep checks'
) from generate_series(1, 15);

-- 2. Operator least privilege & last-admin guard
select throws_ok(
  $$select public.admin_update_profile('00000000-0000-4000-8000-000000000012', '00000000-0000-4000-8000-000000000013', 'admin', 'unlimited', true, null)$$,
  'Operators cannot change roles',
  'operator cannot promote user to admin'
);
select throws_ok(
  $$select public.admin_update_profile('00000000-0000-4000-8000-000000000012', '00000000-0000-4000-8000-000000000011', null, 'free', false, null)$$,
  'Operators cannot modify admins',
  'operator cannot modify admin account'
);
select throws_ok(
  $$select public.admin_update_profile('00000000-0000-4000-8000-000000000011', '00000000-0000-4000-8000-000000000011', 'user', 'free', false, null)$$,
  'Cannot demote the last admin',
  'last admin cannot demote self'
);

-- Operator CAN grant unlimited access to tester and mint invite codes
select is(
  (public.admin_update_profile('00000000-0000-4000-8000-000000000012', '00000000-0000-4000-8000-000000000013', null, 'unlimited', true, now() + interval '7 days')->>'unlimited_access')::boolean,
  true,
  'operator grants expiring unlimited access'
);

-- 3. Scoped invite codes & redemption
select is(
  public.admin_create_invite('00000000-0000-4000-8000-000000000012', 'cuhk-alpha-1', 'CUHK Cohort', 1, 30, null)->>'code',
  'CUHK-ALPHA-1',
  'operator creates normalized invite code'
);
select is(
  (public.redeem_alpha_invite('CUHK-ALPHA-1', '00000000-0000-4000-8000-000000000013')->>'ok')::boolean,
  true,
  'tester redeems invite code'
);
select is(
  public.redeem_alpha_invite('CUHK-ALPHA-1', '00000000-0000-4000-8000-000000000012')->>'reason',
  'exhausted',
  'invite respects max_uses'
);

-- 4. Demand feedback dedup & lookup
select is(
  (public.record_feature_feedback('brainrot_video', '00000000-0000-4000-8000-000000000013', 'devhash1', 'interested', null)->>'interested')::int,
  1,
  'records feedback vote'
);
select is(
  (public.record_feature_feedback('brainrot_video', '00000000-0000-4000-8000-000000000013', 'devhash1', 'would_pay', 'semester_pass')->>'would_pay')::int,
  1,
  'updates vote without duplicating voter'
);
select is(
  public.admin_lookup_user('TESTER@VIBECHECKER.TEST')->>'id',
  '00000000-0000-4000-8000-000000000013',
  'exact email lookup finds user'
);
select ok(
  jsonb_array_length(public.admin_overview()->'audit_log') >= 3,
  'audit log records staff mutations'
);

-- 5. RLS & privilege isolation for authenticated users
set local role authenticated;
set local request.jwt.claim.sub = '00000000-0000-4000-8000-000000000013';

select ok(not has_table_privilege('authenticated', 'public.profiles', 'update'), 'authenticated cannot update profiles');
select ok(not has_table_privilege('authenticated', 'public.alpha_invites', 'select'), 'invites server-only');
select ok(not has_table_privilege('authenticated', 'public.admin_audit_log', 'select'), 'audit log server-only');
select ok(not has_table_privilege('authenticated', 'public.app_config', 'select'), 'app_config server-only');
select ok(not has_table_privilege('authenticated', 'public.feature_feedback', 'select'), 'feedback server-only');
select ok(not has_function_privilege('authenticated', 'public.admin_overview()', 'execute'), 'admin_overview server-only');
select ok(not has_function_privilege('authenticated', 'public.admin_update_profile(uuid,uuid,text,text,boolean,timestamptz)', 'execute'), 'admin_update_profile server-only');

select * from finish();
rollback;
