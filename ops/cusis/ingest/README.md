# AutoCUSIS catalog ingest

From the repository root, validate the pinned snapshot and regenerate the coverage report.

```sh
pnpm cusis:ingest --report docs/plans/autocusis-prerequisite-coverage.md
```

Apply the catalog migration to the target database and set `CUSIS_DATABASE_URL` to a PostgreSQL connection string with the catalog writer permissions. Apply the same validated snapshot with `pnpm cusis:ingest --apply`. Use the `cusis` schema with the Supabase Data API and enable that schema in the target project's exposed schema list. The repository's local Supabase config already includes it.

The ingest reads the Git tree and verifies the Git blob hashes for the selected subject files and each directory's `_scraped_at.txt`. Edit the full SHA and source selection in [pin.ts](src/pin.ts) when reviewing a new upstream snapshot. The initial pin includes the 2026–27 timetable and the v3 files in `no-terms`. The 2025–26 timetable and catalog-only `LSED.json` use schema v1 at this pin. Every selected file must pass v3 validation before the database transaction starts.

The transaction retains previous snapshots and moves the current pointer after a complete load. A repeated SHA reuses its snapshot. A newly imported older scrape remains available in history. The weekly and manually dispatched workflow publishes a coverage artifact. It writes to Postgres when `CUSIS_DATABASE_URL` is configured in GitHub Actions and validates the pin otherwise.

Signed-in catalog clients can call `cusis.search_courses` with a code, title or instructor query. By default it searches the current snapshot. Pass a snapshot ID for a consistent historical read across multiple requests. Meetings with exact dates include ISO weekdays and Hong Kong wall-clock minutes. TBA, contradictory dates and unresolved cohort pairings require a manual timetable check. Requirements with any `unparsed` fragment carry a “check manually” status.

[Coverage report](../../../docs/plans/autocusis-prerequisite-coverage.md) · [Architecture and launch requirements](../../../docs/rfcs/008-autocusis-architecture.md)
