import { randomBytes } from "node:crypto";
import { normalizeCatalog } from "@vibechecker/cusis-catalog";
import pg from "pg";
import { expect, it } from "vitest";
import type { Snapshot } from "./source.ts";
import { storeSnapshot } from "./store.ts";

const connectionString = process.env.CUSIS_TEST_DATABASE_URL;

function fixture(scrapedAt: string): Snapshot {
  const catalog = normalizeCatalog({
    metadata: { schema_version: 3, subject: "ZZZZ", subject_title: "Test", total_courses: 1 },
    courses: [
      {
        subject: "ZZZZ",
        course_code: "1000",
        title: "Catalog Transaction Fixture",
        credits: "1.50 - 2.00",
        terms: [
          {
            term_code: "2420",
            term_name: "2026-27 Term 1",
            schedule: [
              {
                section: "A-LEC (4321)",
                meetings: [
                  {
                    time: "Mo 12:00PM - 1:00PM",
                    dates: "7/9, 21/9",
                    location: "Room A",
                    instructor: "Example Lecturer",
                  },
                ],
                availability: {
                  capacity: "20",
                  enrolled: "10",
                  waitlist_capacity: "9",
                  waitlist_total: "0",
                  available_seats: "10",
                  status: "Open",
                },
              },
            ],
          },
        ],
      },
    ],
  });
  return {
    sha: randomBytes(20).toString("hex"),
    scrapedAt,
    sourceFiles: 1,
    sourceScrapes: { "2026-27": scrapedAt },
    catalogs: [catalog],
  };
}

it.skipIf(!connectionString)(
  "publishes atomically, keeps history and grants only authenticated reads",
  async () => {
    const writer = new pg.Client({ connectionString });
    const rival = new pg.Client({ connectionString });
    try {
      await Promise.all([writer.connect(), rival.connect()]);
      await Promise.all([
        writer.query("set role service_role"),
        rival.query("set role service_role"),
      ]);
      const current = fixture("2020-01-01T00:00:00Z");
      const attempts = await Promise.all([
        storeSnapshot(writer, current),
        storeSnapshot(rival, current),
      ]);
      const id = attempts[0]!.id;
      expect(attempts[1]!.id).toBe(id);
      expect(attempts.filter((result) => result.created && result.promoted)).toHaveLength(1);
      const older = await storeSnapshot(writer, fixture("2019-01-01T00:00:00Z"));
      expect(older).toMatchObject({ created: true, promoted: false });

      const invalid = fixture("2021-01-01T00:00:00Z");
      invalid.catalogs[0]!.courses[0]!.units.max = 0;
      await expect(storeSnapshot(writer, invalid)).rejects.toMatchObject({ code: "23514" });
      expect(
        (await writer.query("select id from cusis.snapshots where source_sha = $1", [invalid.sha]))
          .rowCount,
      ).toBe(0);
      expect((await writer.query("select snapshot_id from cusis.current_snapshot")).rows).toEqual([
        { snapshot_id: id },
      ]);

      await rival.query("set role authenticated");
      for (const query of ["zzzz1000", "Transaction Fixture", "Example Lecturer"]) {
        expect(
          (await rival.query("select code from cusis.search_courses($1)", [query])).rows,
        ).toEqual([{ code: "ZZZZ1000" }]);
      }
      expect(
        (await rival.query("select code from cusis.search_courses('ZZZZ1000', $1)", [older.id]))
          .rowCount,
      ).toBe(1);
      expect(
        (await rival.query("select dates::text from cusis.meetings where snapshot_id = $1", [id]))
          .rows,
      ).toEqual([{ dates: "{2026-09-07,2026-09-21}" }]);
      await expect(
        rival.query("update cusis.current_snapshot set snapshot_id = $1", [older.id]),
      ).rejects.toMatchObject({ code: "42501" });
      await rival.query("set role anon");
      await expect(rival.query("select * from cusis.courses")).rejects.toMatchObject({
        code: "42501",
      });
    } finally {
      await Promise.all([writer.end(), rival.end()]);
    }
  },
  15_000,
);
