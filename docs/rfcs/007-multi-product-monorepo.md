# RFC-007 · Multi-product monorepo

Phase A establishes product boundaries ahead of AutoCUSIS. The existing detector remains the reference for behavior and verification. [AutoCUSIS architecture](008-autocusis-architecture.md)

## Ownership

| Path | Owner and responsibility |
| --- | --- |
| `apps/web` | VibeChecker detector UI, account routes and inference proxy |
| `packages/contracts`, `engine`, `services/inference`, `eval` | Detector wire format, scoring, admission and evaluation |
| `apps/autocusis` | AutoCUSIS workspace. The app ships in Phase E. |
| `packages/server-kit` | Shared server functions for Node.js and Next.js |
| `supabase` | Shared project and migration history. AutoCUSIS owns the planned `cusis` schema. |

Root [AGENTS.md](../../AGENTS.md) defines the toolchain and repository checks. Product and component instructions carry the detector's data-handling rules, model parity and release requirements, and the planner's own privacy and service rules.

Each app owns its origin, cookies, secrets and external service calls. AutoCUSIS will use the shared Supabase Auth project and its own host-only cookie name. It will keep planner data in `cusis`. Detector request signing, quotas, cache keys, retry grants and essay handling belong to the detector.

## Shared server functions

`@vibechecker/server-kit` provides environment access, timing-safe comparison, bounded UTF-8 request reads, action- and host-bound Turnstile verification and signed device identities. Device signing takes the app's secret name. The Next.js `/auth` export provides the cookie-backed Supabase client, verified viewer lookup, origin checks and private JSON responses.

The detector retains its default Supabase cookie name, `vc_device` format and signing secret. Its routes still expect the `quick_check`, `deep_check` and `auth_check` Turnstile actions. The extraction keeps the detector's existing environments, response formats and deployment settings.

## Verification

`pnpm verify` checks the generated JSON and Pydantic detector contracts, then runs the workspace's TypeScript and unit test scripts. The AutoCUSIS CI job checks the planner's workspace dependency graph. In Phase A that graph includes the shared server kit. The existing CI checks continue to exercise the Python suite, CPU model goldens, database policies and detector Playwright suite. Record Phase A results in the [AutoCUSIS evidence log](../plans/autocusis-evidence.md).

## RFC numbering

RFC 007 and RFC 008 are assigned to the monorepo and AutoCUSIS. The steering brief's future writing-service RFC takes the next free number when written. The original detector master plan also used provisional numbers 007–009 for data licensing, model staleness and ESL ethics. Assign available numbers if those proposals become standalone RFCs.
