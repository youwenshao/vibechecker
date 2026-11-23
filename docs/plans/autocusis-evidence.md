# AutoCUSIS verification evidence

## Phase A · Monorepo restructure

The detector baseline is `64016d0`. It includes 18 Playwright cases. The extraction preserves the detector's existing test files.

| Check | Result |
| --- | --- |
| Frozen pnpm lockfile | All five workspace projects accepted the lockfile. |
| `pnpm verify` | Generated contracts and TypeScript checks passed. The detector passed 15 unit tests and the server kit passed four. |
| AutoCUSIS CI commands | The filtered dependency graph typechecked and passed all four server-kit cases. |
| `uv run --locked pytest` | Ubuntu 24.04 and Python 3.12 passed 99 tests with one optional backend module skipped. Windows Application Control blocked spaCy native modules during the initial run. |
| `pnpm --filter @vibechecker/web e2e` | All 18 cases passed against the production build and local service fixtures. |
| CPU engine tests | MLX CPU 0.32.4, PyTorch 2.15.0+cpu and Transformers 5.23.0 passed 34 engine tests, including the cross-framework numerical cases. The Apple Metal case skipped. CUDA hardware was unavailable on this host. |

## Phase B · Catalog

The local ingest loaded 382 v3 subject files from EagleZhen's pinned commit `7bb3f42aa0b0f050848fc9690d1f97ae03df401f`. It created 8,983 course records, 6,681 term offerings, 18,621 sections and 37,826 meeting records. Of those meetings, 8,241 were TBA and 41 had a time that could not be used for conflict checks. There were 231 section pairings marked for manual review. A second full run returned the original snapshot ID. An authenticated query found `CSCI2100` in the current snapshot. [Coverage by subject](autocusis-prerequisite-coverage.md)

| Check | Result |
| --- | --- |
| `pnpm verify` | Frozen detector contracts, workspace types, 13 catalog unit cases, two source-integrity cases and the existing unit tests passed. |
| Catalog integration | Concurrent retries, rollback, historical reads, code/title/instructor search and reader permissions passed on Supabase Postgres 17.12. |
| Supabase security advisors | The local database reported one existing warning for `pg_cron` in `public`. |
| Detector database verification | The existing Phase 0, 1 and 2 SQL checks passed after applying the catalog migration. |
| `uv run --locked --no-sync pytest` | Ubuntu passed 111 tests, including the MLX CPU and PyTorch numerical tests. The Metal case skipped. CUDA was unavailable on this host. |
| `pnpm --filter @vibechecker/web e2e` | All 18 existing Playwright cases passed against the production build. |
