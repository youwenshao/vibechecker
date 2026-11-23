import type { Client } from "pg";
import type { Snapshot } from "./source.ts";

const tables = {
  subjects: ["code", "title"],
  courses: [
    "code",
    "subject",
    "title",
    "description",
    "academic_career",
    "units_min",
    "units_max",
    "requirements",
  ],
  offerings: ["course_code", "term_code", "term_name", "academic_year"],
  sections: [
    "course_code",
    "term_code",
    "class_number",
    "label",
    "component",
    "cohort",
    "pairing",
    "attributes",
    "requirements",
    "capacity",
    "enrolled",
    "waitlist_capacity",
    "waitlist_total",
    "available_seats",
    "availability_status",
  ],
  meetings: [
    "course_code",
    "term_code",
    "class_number",
    "ordinal",
    "location",
    "instructor",
    "source_time",
    "source_dates",
    "manual_reason",
    "weekday",
    "start_minute",
    "end_minute",
    "dates",
  ],
} as const;

type Relation = keyof typeof tables;
type Rows = { [K in Relation]: Record<(typeof tables)[K][number], unknown>[] };

function catalogRows(catalogs: Snapshot["catalogs"]): Rows {
  const rows: Rows = { subjects: [], courses: [], offerings: [], sections: [], meetings: [] };
  const subjects = new Set<string>();
  for (const catalog of catalogs) {
    if (!subjects.has(catalog.subject)) {
      rows.subjects.push({ code: catalog.subject, title: catalog.title });
      subjects.add(catalog.subject);
    }
    for (const course of catalog.courses) {
      rows.courses.push({
        code: course.code,
        subject: course.subject,
        title: course.title,
        description: course.description,
        academic_career: course.academicCareer,
        units_min: course.units.min,
        units_max: course.units.max,
        requirements: course.requirements,
      });
      for (const offering of course.offerings) {
        const offeringKey = { course_code: course.code, term_code: offering.termCode };
        rows.offerings.push({
          ...offeringKey,
          term_name: offering.termName,
          academic_year: offering.academicYear,
        });
        for (const section of offering.sections) {
          const sectionKey = { ...offeringKey, class_number: section.classNumber };
          const seats = section.availability;
          rows.sections.push({
            ...sectionKey,
            label: section.label,
            component: section.component,
            cohort: section.cohort,
            pairing: section.pairing,
            attributes: section.attributes,
            requirements: section.requirements,
            capacity: seats.capacity,
            enrolled: seats.enrolled,
            waitlist_capacity: seats.waitlistCapacity,
            waitlist_total: seats.waitlistTotal,
            available_seats: seats.availableSeats,
            availability_status: seats.status,
          });
          section.meetings.forEach((meeting, ordinal) => {
            const schedule =
              meeting.kind === "scheduled"
                ? {
                    manual_reason: null,
                    weekday: meeting.weekday,
                    start_minute: meeting.startMinute,
                    end_minute: meeting.endMinute,
                    dates: meeting.dates,
                  }
                : {
                    manual_reason: meeting.reason,
                    weekday: null,
                    start_minute: null,
                    end_minute: null,
                    dates: [],
                  };
            rows.meetings.push({
              ...sectionKey,
              ...schedule,
              ordinal,
              location: meeting.location,
              instructor: meeting.instructor,
              source_time: meeting.sourceTime,
              source_dates: meeting.sourceDates,
            });
          });
        }
      }
    }
  }
  return rows;
}

export async function storeSnapshot(client: Client, snapshot: Snapshot) {
  await client.query("begin");
  try {
    // Serialize publishes so retries observe the committed winner and an older scrape cannot replace it.
    await client.query("select pg_advisory_xact_lock(hashtextextended('cusis.catalog.ingest', 0))");
    const existing = await client.query<{ id: string }>(
      "select id from cusis.snapshots where source_sha = $1",
      [snapshot.sha],
    );
    if (existing.rows[0]) {
      await client.query("commit");
      return { id: existing.rows[0].id, created: false, promoted: false };
    }

    const created = await client.query<{ id: string }>(
      "insert into cusis.snapshots (source_sha, scraped_at, source_scrapes, source_files) values ($1, $2, $3, $4) returning id",
      [snapshot.sha, snapshot.scrapedAt, snapshot.sourceScrapes, snapshot.sourceFiles],
    );
    const { id } = created.rows[0]!;
    const rows = catalogRows(snapshot.catalogs);
    for (const table of Object.keys(tables) as Relation[]) {
      const columns = tables[table].join(", ");
      const sql =
        "insert into cusis." +
        table +
        " (snapshot_id, " +
        columns +
        ") " +
        "select $1, " +
        columns +
        " from jsonb_populate_recordset(null::cusis." +
        table +
        ", $2::jsonb)";
      for (let i = 0; i < rows[table].length; i += 2000) {
        await client.query(sql, [id, JSON.stringify(rows[table].slice(i, i + 2000))]);
      }
    }

    const promoted = await client.query(
      "insert into cusis.current_snapshot as current (singleton, snapshot_id) values (true, $1) " +
        "on conflict (singleton) do update set snapshot_id = excluded.snapshot_id " +
        "where (select scraped_at from cusis.snapshots where id = current.snapshot_id) <= $2::timestamptz",
      [id, snapshot.scrapedAt],
    );
    await client.query("commit");
    return { id, created: true, promoted: promoted.rowCount === 1 };
  } catch (error) {
    await client.query("rollback");
    throw error;
  }
}
