create schema cusis;
create schema if not exists extensions;
create extension if not exists pg_trgm with schema extensions;

revoke all on schema cusis from public, anon, authenticated, service_role;
grant usage on schema cusis to authenticated, service_role;

create table cusis.snapshots (
  id uuid primary key default gen_random_uuid(),
  source_sha text not null unique check (source_sha ~ '^[0-9a-f]{40}$'),
  scraped_at timestamptz not null,
  source_scrapes jsonb not null check (jsonb_typeof(source_scrapes) = 'object'),
  source_files integer not null check (source_files > 0),
  imported_at timestamptz not null default now()
);

create table cusis.current_snapshot (
  singleton boolean primary key default true check (singleton),
  snapshot_id uuid not null references cusis.snapshots(id)
);

create table cusis.subjects (
  snapshot_id uuid not null references cusis.snapshots(id),
  code text not null,
  title text not null,
  primary key (snapshot_id, code)
);

create table cusis.courses (
  snapshot_id uuid not null,
  code text not null,
  subject text not null,
  title text not null,
  description text not null,
  academic_career text not null,
  units_min numeric(5,2) not null check (units_min >= 0),
  units_max numeric(5,2) not null check (units_max >= units_min),
  requirements jsonb check (requirements is null or jsonb_typeof(requirements) = 'object'),
  primary key (snapshot_id, code),
  foreign key (snapshot_id, subject) references cusis.subjects(snapshot_id, code)
);

create table cusis.offerings (
  snapshot_id uuid not null,
  course_code text not null,
  term_code text not null check (term_code ~ '^[0-9]{4}$'),
  term_name text not null,
  academic_year smallint not null check (academic_year between 2000 and 9999),
  primary key (snapshot_id, course_code, term_code),
  foreign key (snapshot_id, course_code) references cusis.courses(snapshot_id, code)
);

create table cusis.sections (
  snapshot_id uuid not null,
  course_code text not null,
  term_code text not null,
  class_number text not null check (class_number ~ '^[0-9]+$'),
  label text not null,
  component text not null,
  cohort text,
  pairing text not null check (pairing in ('known', 'manual')),
  attributes text not null,
  requirements jsonb check (requirements is null or jsonb_typeof(requirements) = 'object'),
  capacity integer not null check (capacity >= 0),
  enrolled integer not null check (enrolled >= 0),
  waitlist_capacity integer not null check (waitlist_capacity >= 0),
  waitlist_total integer not null check (waitlist_total >= 0),
  available_seats integer not null check (available_seats >= 0),
  availability_status text not null check (availability_status in ('Open', 'Closed', 'Wait List')),
  primary key (snapshot_id, course_code, term_code, class_number),
  foreign key (snapshot_id, course_code, term_code)
    references cusis.offerings(snapshot_id, course_code, term_code)
);

create table cusis.meetings (
  snapshot_id uuid not null,
  course_code text not null,
  term_code text not null,
  class_number text not null,
  ordinal integer not null check (ordinal >= 0),
  location text not null,
  instructor text not null,
  source_time text not null,
  source_dates text not null,
  manual_reason text check (manual_reason in ('unscheduled', 'invalid-time', 'invalid-dates')),
  weekday smallint check (weekday between 1 and 7),
  start_minute smallint check (start_minute >= 0),
  end_minute smallint check (end_minute < 1440),
  dates date[] not null,
  check (
    (manual_reason is null and weekday is not null and start_minute is not null and
      end_minute is not null and start_minute < end_minute and cardinality(dates) > 0)
    or (manual_reason is not null and weekday is null and start_minute is null and
      end_minute is null and cardinality(dates) = 0)
  ),
  primary key (snapshot_id, course_code, term_code, class_number, ordinal),
  foreign key (snapshot_id, course_code, term_code, class_number)
    references cusis.sections(snapshot_id, course_code, term_code, class_number)
);

create index current_snapshot_snapshot on cusis.current_snapshot(snapshot_id);
create index courses_subject on cusis.courses(snapshot_id, subject);
create index offerings_term on cusis.offerings(snapshot_id, term_code);
create index courses_code_trgm on cusis.courses using gin (code extensions.gin_trgm_ops);
create index courses_title_trgm on cusis.courses using gin (title extensions.gin_trgm_ops);
create index meetings_instructor_trgm on cusis.meetings using gin (instructor extensions.gin_trgm_ops);

revoke all on all tables in schema cusis from public, anon, authenticated, service_role;
grant select on all tables in schema cusis to authenticated, service_role;
grant insert on all tables in schema cusis to service_role;
grant update (snapshot_id) on cusis.current_snapshot to service_role;

do $policies$
declare
  relation text;
begin
  foreach relation in array array['snapshots', 'current_snapshot', 'subjects',
    'courses', 'offerings', 'sections', 'meetings'] loop
    execute format('alter table cusis.%I enable row level security', relation);
    execute format('create policy catalog_read on cusis.%I for select to authenticated using (true)', relation);
  end loop;
end
$policies$;

create function cusis.search_courses(p_query text, p_snapshot_id uuid default null, p_limit int default 20)
returns table (code text, subject text, title text, units_min numeric, units_max numeric)
language sql stable security invoker set search_path = '' as $$
  with input as (
    select trim(p_query) as query,
      '%' || replace(replace(replace(trim(p_query), E'\\', E'\\\\'), '%', E'\\%'), '_', E'\\_') || '%' as pattern,
      coalesce(p_snapshot_id, (select snapshot_id from cusis.current_snapshot)) as snapshot_id
    where length(trim(p_query)) between 2 and 120
  ), matches as (
    select c.code, greatest(extensions.similarity(c.code, i.query), extensions.similarity(c.title, i.query)) as score
    from input i join cusis.courses c on c.snapshot_id = i.snapshot_id
    where c.code ilike i.pattern or c.title ilike i.pattern
      or c.code operator(extensions.%) i.query or c.title operator(extensions.%) i.query
    union all
    select m.course_code, extensions.similarity(m.instructor, i.query)
    from input i join cusis.meetings m on m.snapshot_id = i.snapshot_id
    where m.instructor ilike i.pattern or m.instructor operator(extensions.%) i.query
  ), ranked as (
    select matches.code, max(matches.score) as score from matches group by matches.code
  )
  select c.code, c.subject, c.title, c.units_min, c.units_max
  from input i
  join cusis.courses c on c.snapshot_id = i.snapshot_id
  join ranked r on r.code = c.code
  order by (lower(c.code) = lower(i.query)) desc, r.score desc, c.code
  limit greatest(1, least(coalesce(p_limit, 20), 50));
$$;
revoke all on function cusis.search_courses(text, uuid, int) from public, anon;
grant execute on function cusis.search_courses(text, uuid, int) to authenticated, service_role;
