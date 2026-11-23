import { writeFile } from "node:fs/promises";
import { parseArgs } from "node:util";
import pg from "pg";
import { catalogPin } from "./pin.ts";
import { coverageReport } from "./report.ts";
import { fetchSnapshot } from "./source.ts";
import { storeSnapshot } from "./store.ts";

async function main() {
  const { values } = parseArgs({
    options: { apply: { type: "boolean" }, report: { type: "string" } },
  });
  const connectionString = values.apply ? process.env.CUSIS_DATABASE_URL : undefined;
  if (values.apply && !connectionString)
    throw new Error("CUSIS_DATABASE_URL is required for --apply");

  const snapshot = await fetchSnapshot(catalogPin);
  if (values.report) await writeFile(values.report, coverageReport(snapshot), "utf8");
  const courses = snapshot.catalogs.flatMap((catalog) => catalog.courses);
  const offerings = courses.flatMap((course) => course.offerings);
  const sections = offerings.flatMap((offering) => offering.sections);
  const meetings = sections.flatMap((section) => section.meetings);
  const result = {
    sha: snapshot.sha,
    scrapedAt: snapshot.scrapedAt,
    files: snapshot.sourceFiles,
    courses: courses.length,
    offerings: offerings.length,
    sections: sections.length,
    meetings: meetings.length,
    manualMeetings: meetings.filter((meeting) => meeting.kind === "manual").length,
    manualPairings: sections.filter((section) => section.pairing === "manual").length,
  };
  if (!connectionString) {
    console.log(JSON.stringify(result));
    return;
  }

  const client = new pg.Client({
    connectionString,
    connectionTimeoutMillis: 10_000,
    statement_timeout: 120_000,
  });
  try {
    await client.connect();
    const imported = await storeSnapshot(client, snapshot);
    console.log(JSON.stringify({ ...result, ...imported }));
  } finally {
    await client.end();
  }
}

main().catch((error: unknown) => {
  console.error(error instanceof Error ? error.message : "Catalog ingest failed");
  if (error instanceof Error && error.cause instanceof Error) console.error(error.cause.message);
  process.exitCode = 1;
});
