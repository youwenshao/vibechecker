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

## Phase D · Agent runtime

AI SDK 6.0.336 and the DeepSeek provider 2.0.82 serialized all nine tools with strict schemas and a pseudonymous `user_id` at the beta endpoint. The scripted evaluations exercised course lookup, constraint extraction, infeasibility, the approval boundary, off-topic refusal responses and invented course codes. The mock model supplied the responses for those cases. [Runtime setup and evaluation commands](../../apps/autocusis/README.md)

| Check | Result |
| --- | --- |
| Mock evaluation | 68 cases passed, including the serialized provider requests, bounded retries, cancellation and settlement after a billed step. |
| Local Supabase Postgres 17.12 | Ten agent cases and the catalog integration passed. A concurrent burst across 50 users admitted 12 at the configured cap and returned busy to 38. |
| Local PostgREST 14.18 | A turn retrieved catalog meetings through the Supabase client, settled its lease and applied a reviewed proposal through the server RPC. |
| Supabase security advisors | The local report contained the existing warning for `pg_cron` in `public`. |
| Repository verification | `pnpm verify`, 18 detector Playwright cases, and the existing detector database checks passed. Ubuntu passed 111 Python tests, including CPU numerical parity, and skipped the Metal case. |

The live evaluation workflow is opt-in and was skipped in this run. Production degree planning and audit remain gated on human review of the Phase C rule sets.

## Phase E · Planner and privacy

The planner uses the repository palette and typography, with a conversation and structured plan side by side on desktop and stacked on narrow screens. Design grounding informed the compact history control, composer, and grouped plan views. [Repository design](../design/DESIGN.md) · [Otter AI screen](https://mobbin.com/screens/aa248857-13e4-4106-ad47-da80950aa7e3) · [Plane screen](https://mobbin.com/screens/4fbfb870-ea90-4187-b74a-ca477ea4b864) · [Inspo archive](https://inspomcp.dev/screens/linear-app) · [21st assistant tabs](https://dev.21st.dev/%40shadcnspace/components/tabs-10)

The English and Hong Kong Traditional Chinese privacy notices disclose mainland China processing and link the current DeepSeek Open Platform policies. The planner stores a versioned consent grant, removes common identifiers before generation, and encrypts history with a dedicated wrapping key. [DeepSeek Open Platform privacy policy](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html) · [DeepSeek Open Platform terms](https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html)

| Check | Result |
| --- | --- |
| Planner Playwright | Six Chromium cases against Supabase Postgres 17.12 and PostgREST 14.18 with synthetic OAuth, Turnstile, and DeepSeek responses. Covers both languages, signed-in consent, confirmed courses, saved constraints and plans, and deletion. |
| Accessibility | Nine axe scans across the unauthenticated workspace, consent, plan and approval states, deletion dialog, and bilingual privacy pages. Keyboard navigation and narrow reduced-motion rendering are covered. |
| Database and encryption | Owner visibility, private RPC permissions, atomic rollback on invalid history, idempotent settlement, quota retention after deletion, and scheduled expiry verified locally. Envelope tests checked ciphertext tampering, the key, and all three record identifiers. |
| Repository regression | `pnpm verify`, the ten agent database cases, the catalog and detector database tests, all 18 detector Playwright cases, and 111 Python tests passed. The Apple Metal case skipped. |
| Supabase security advisor | The only warning was the existing `pg_cron` extension in `public`. |

The hosted planner origin, credentials, and production rule review are release prerequisites. [Planner setup and local browser commands](../../apps/autocusis/README.md)

## Phase F · Launch readiness · 24 November 2026

The repository’s original code is now AGPL-3.0-only. The root license text matches the license at the pinned EagleZhen commit. Both apps offer the exact deployed version’s Corresponding Source through their footers when `NEXT_PUBLIC_CORRESPONDING_SOURCE_URL` is configured. The existing catalog credit names EagleZhen and displays the catalog date. Third-party material retains its respective terms. [Repository license](../../LICENSE) · [Pinned upstream license](https://github.com/EagleZhen/another-cuhk-course-planner/blob/7bb3f42aa0b0f050848fc9690d1f97ae03df401f/LICENSE) · [AGPL section 13](https://www.gnu.org/licenses/agpl-3.0.html#section13)

| Gate | Result |
| --- | --- |
| Catalog provenance | `pnpm cusis:ingest` revalidated 382 files at `7bb3f42aa0b0f050848fc9690d1f97ae03df401f`. The 22 November snapshot contains 8,983 courses and 6,681 offerings. [Pinned tree](https://github.com/EagleZhen/another-cuhk-course-planner/tree/7bb3f42aa0b0f050848fc9690d1f97ae03df401f) |
| 50-user mock load | Through the real SDK runner, PostgREST, and Supabase Postgres, the first wave admitted 12 users and returned busy to 38. All 50 then reached the mocked provider. Forty-two completed and eight exhausted their retries. The provider served 80 HTTP attempts, including 38 rate limits. Successful turns accounted for 5,040 tokens, and exhausted 429s charged zero. Duplicate requests replayed without generation, a competing tab received 409, and both the per-user lease limit and reserved and reconciled daily budgets held. |
| Live DeepSeek smoke | `pnpm --filter @vibechecker/autocusis eval:live` passed off-topic refusal, grounded catalog lookup, and a Monday-off proposal through the live `deepseek-flash` beta endpoint. The inputs, student profile, and catalog fixture were synthetic. |
| Branch security review | Reviewed session and same-origin checks, Turnstile action and host binding, consent, proposal ownership and revision checks, envelope encryption, deletion and expiry, and outbound redaction. Hardened the HTTPS settings for hosted planner and Supabase endpoints and expanded redaction for grouped IDs and phone numbers. All 14 planner tables had RLS. Catalog, history, and agent transaction checks passed locally. |
| Automated scans | Gitleaks scanned the AutoCUSIS commit range and staged release diff without detecting a committed secret. `pnpm audit --prod` reported zero advisories across 377 runtime dependencies. The Supabase security advisor reported the existing `pg_cron` extension warning in `public`. |
| Regression checks | `pnpm verify`, six planner Chromium cases and nine axe scans, 18 detector browser cases, and 111 Python tests passed. The browser suites verified the source offer in both apps. The Apple Metal case skipped. |

On Node 24.19.0 the standalone run took 5.04 seconds from the burst through the last mock turn, with a first-wave admission p95 of 688 ms. With browser builds and regression tests sharing the host, the same assertions passed in 29.6 seconds with an admission p95 of 6.87 seconds. These timings cover the local runner and database path.

### Open launch gates

- The upstream AGPL file records the grant for material it covers. The plan’s separate written catalog permission and approval to redistribute the scraped CUHK data still need to be recorded.
- New Asia is the configured pilot college. Confirm it for the initial cohort and obtain human approval of the programme and college requirements before enabling production degree planning and audit.
- Verify hosted abuse limits for conversation creation and manual proposals, which use separate paths from the model quota.

## Private staging · 24 November 2026

The detector staging domain serves a Preview rebuild of production deployment `dpl_LwYbkw6hZQzR2zo16J9HfFyci6KY`. Vercel records that deployment as the source for `dpl_8APnE9BhMsZyVQmzkqVJ2SgpVkGh`. Both detector domains returned HTTP 200 on `/en`, and the production alias still resolves to the original deployment.

AutoCUSIS runs in the separate `autocusis-staging` Vercel project. Preview `dpl_Gb28XnD8E4oy6cuAcorHW6EZzv2P` deploys `28130ea9c8dfd80d28966aaecf0f6f761452c5f2` from `codex/autocusis-phase-a`. Vercel Authentication gate checks returned redirects for unauthenticated requests to `/en`, `/zh-HK`, the Auth callback and the source archive. The default production hostname returned 404. [Private planner](https://autocusis-staging-private-youwenshao.vercel.app/en)

| Check | Result |
| --- | --- |
| Supabase catalog and privacy | Staging holds the 382-file snapshot at `7bb3f42aa0b0f050848fc9690d1f97ae03df401f`. All 14 planner tables have RLS. PostgREST serves the `cusis` schema to the server role. The database denies schema access to `anon` and `authenticated`, and a request with a publishable key returned HTTP 401 and PostgreSQL `42501`. |
| Supabase Auth | Added both exact private callback URLs. Both locale-specific Supabase authorize requests reached Google. The English browser sign-in started at 11:56:45 HKT with HTTP 200 and reached `GET /api/auth/callback` at 11:56:52 HKT with HTTP 307. The browser reached the authenticated planner and kept its session after reload. |
| Turnstile | The managed widget is restricted to the private hostname. Turnstile passed for sign-in and the browser chat. Siteverify rejected a synthetic invalid token with `invalid-input-response`. |
| DeepSeek | The signed-in lookup completed with HTTP 200 at 11:59:57 HKT. The structured catalog result showed **CSCI2100 · Data Structures · 3 units**. It was still present after reload. The chat incorrectly marked terms 2420 and 2430 as unverified course codes. Both term codes match the pinned catalog. The direct live evaluation also previously flagged `TERM2610` before passing on retry. |
| Corresponding Source | Both localized footers offered the protected archive. The English download matched the SHA-256 of the Git archive for the deployed commit, `7c158d314f0c3c9de5374def9ddb6874a425ca4b9d44b7a6dd3fe0540b94cd67`. |

Public launch remains gated on written catalog redistribution approval and human review of the pilot degree rules. The hosted app uses the production rule loader, which rejects the draft rules.

### Product navigation and public hostname

The VibeChecker header links to AutoCUSIS on the same locale path. The AutoCUSIS toolbar links back to the matching VibeChecker home page. Both links use same-tab navigation and send no referrer. The detector only shows its AutoCUSIS link when built with `NEXT_PUBLIC_AUTOCUSIS_ENABLED=1`.

`pnpm verify`, 18 detector browser cases and six planner browser cases passed, including the localized link assertions and existing accessibility scans. The detector suite used isolated loopback ports because the default ports were occupied.

The public destination is `https://autocusis.vibechecker.io`. After the launch approvals, attach the hostname to the AutoCUSIS deployment, use it for `AUTOCUSIS_ORIGIN`, configure Turnstile for that hostname, and allow the exact `/api/auth/callback?locale=en` and `/api/auth/callback?locale=zh-HK` URLs in Supabase. Verify both localized paths, sign-in, a chat lookup and the exact-release source offer on the custom host before enabling the link in the detector build. The private preview uses its separate protected hostname.

### Term-code retest · 24 November 2026

The private AutoCUSIS Preview `dpl_D2TUweGge1Rr23QSJtgs4yMNeFKn` and VibeChecker navigation Preview `dpl_A6tHWV7g46SiwveUNa3Ungm7uDqi` both serve commit `e810c78`. Both required Vercel Authentication for anonymous requests.

After completing Turnstile in a fresh signed-in chat, the CSCI2100 lookup returned **Data Structures · 3 units** and listed terms **2420** and **2430** without unverified-course warnings. Vercel recorded `POST /api/turn` with HTTP 200 at 12:28:18 HKT.

The live reply emphasized the term numbers with Markdown. A separate check passed the original plain-text phrase “offered in terms 2420 and 2430” through the validator against the pinned staging catalog. It verified CSCI2100 and returned zero unknown codes. The same check kept warnings for the invented course codes `FAKE2420` and `FAKE2430`.

Public launch remains gated on written catalog redistribution approval and human review of the pilot degree rules.

### Public beta decision · 24 November 2026

The release owner waived the separate written catalog approval and the human review requirement for this unverified beta. The release retains the pinned catalog attribution and AGPL Corresponding Source offer. Pilot rules retain their draft status and empty reviewer fields. The server option `AUTOCUSIS_UNVERIFIED_BETA=1` enables these rules alongside a bilingual disclosure in the workspace and unverified labels on degree results. The reviewed-only loader remains the default.

Production serves commit `5652df5846fca496451ecfb0e41d9c9c994f719d` through AutoCUSIS deployment `dpl_FU27KbriwkqQ8QsRBNgqvRB8GDLV` and detector deployment `dpl_J6uMCsZpPU3oTaa67UuMQ3NyqUc8`. The two production sites link to the matching locale on the other product. Both staging aliases still serve their prior deployments. [AutoCUSIS production](https://autocusis.vibechecker.io/en) · [VibeChecker production](https://vibechecker.io/en)

| Check | Result |
| --- | --- |
| Production HTTPS and navigation | The public English and Traditional Chinese paths returned HTTP 200 and displayed the unverified beta notice on AutoCUSIS. Both sites offered the reciprocal locale-specific links. Cloudflare and Google public DNS returned Vercel’s recommended CNAME. |
| Auth and Turnstile | Supabase has the two exact production callback URLs, and both locale-specific authorization requests redirect to Google. The production-only Turnstile widget rejected an invalid token through the hosted Auth route with HTTP 403. A signed-out chat request returned HTTP 401. |
| Catalog and history | The hosted planner API returned the pinned catalog date. The production deployment uses the existing Supabase project and preserves the history wrapping key across the private and public deployments. The production detector quota endpoint returned HTTP 200. |
| AGPL Corresponding Source | Both public archive downloads returned HTTP 200 and matched SHA-256 `42b74e652266645ec4fd227dca3947c226ab18b6b56441ed2434239e8af2c162`. The archive contains the deployed revision’s source and license. |
| Regression | `pnpm verify` and all six planner browser cases passed, including the bilingual beta notice, draft degree results and accessibility checks. The direct live DeepSeek evaluation passed with the credential configured for production. |

The production browser sign-in and course lookup could not be completed from the launch workstation. Its Tailscale resolver still returned a cached negative DNS response, while public resolvers returned the new CNAME and HTTPS checks with the authoritative addresses passed.
