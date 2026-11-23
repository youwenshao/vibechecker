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

## Phase C · Requirements and solver

The versioned 2025–26 and 2026–27 drafts cover CSCI, AIST, CHLL, University Core and New Asia College GE. The default loader rejects drafts until each rule has a human reviewer and date. CSCI and AIST elective eligibility follows a manual review path because the public materials give the credit totals and refer students to their intake Study Schemes for course lists. [Rule sources and review scope](../../data/cusis/requirements/README.md)

`pnpm cusis:bench` used all 8,983 courses at catalog SHA `7bb3f42aa0b0f050848fc9690d1f97ae03df401f`, Node 24.19.0 on Windows, and an Intel Core Ultra 7 258V. Each fixture solved a six-course published timetable and generated a degree sequence across a horizon of eight terms. The measurements exclude catalog loading and include 30 samples per fixture after five warmups.

| Fixture | Timetable p95 | Degree p95 | Degree assignments | Estimated assignments |
| --- | ---: | ---: | ---: | ---: |
| CSCI second-year | 1.99 ms | 281.88 ms | 19 | 6 |
| AIST second-year | 1.42 ms | 369.98 ms | 24 | 13 |
| CHLL capstone | 16.62 ms | 585.90 ms | 15 | 3 |

The TypeScript implementation met the 500 ms timetable and 3 s degree gates for all fixtures. The degree timings cover partial plans with unresolved audits, including rules that need programme review.

`pnpm verify` passed with eight rule tests and 14 solver tests. The fast-check cases compared 120 generated timetable inputs against exhaustive search and checked prerequisite order and conflicts on 100 generated degree inputs. The 18 existing Playwright cases passed. Ubuntu passed 111 Python tests with the CPU backend dependencies installed and skipped the Metal case. CUDA hardware was unavailable on this host.
