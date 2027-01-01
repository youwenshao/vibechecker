---
name: AutoCUSIS architecture plan
overview: "Build AutoCUSIS as a second app in the vibechecker monorepo: a signed-in chat agent on DeepSeek that turns a student's needs into typed constraints and calls a deterministic catalog, requirements and solver core to produce timetables, multi-term plans and degree audits. First restructure the repo around multiple products, then add the catalog, solver, agent and app in stages, each with its own checks."
todos:
  - id: rfc007
    content: Write RFC 007 (multi-product monorepo) and RFC 008 (AutoCUSIS architecture, agent, concurrency, privacy) per docs/rfcs/README.md
    status: pending
  - id: restructure
    content: "Phase A: split AGENTS.md, extract packages/server-kit from apps/web, widen pnpm verify and CI; all existing tests pass unchanged"
    status: pending
  - id: catalog
    content: "Phase B: cusis-catalog schemas and normalisation, prerequisite parser with coverage report, ingest at a pinned SHA, cusis catalog migration"
    status: pending
  - id: requirements
    content: "Phase C1: requirements rule format plus reviewed pilot data (CSCI, AIST, CHLL, university core, one college GE; STAT stretch)"
    status: pending
  - id: solver
    content: "Phase C2: cusis-solver term, multi-term and audit with property tests, fixture students and latency gates"
    status: pending
  - id: agent
    content: "Phase D: strict DeepSeek tools, ToolLoopAgent runner, approval-gated writes, leases, budgets, output guard, eval harness"
    status: pending
  - id: app
    content: "Phase E: apps/autocusis UI, consent and redaction, encrypted messages, RLS, retention, en/zh-HK privacy pages, e2e"
    status: pending
  - id: launch
    content: "Phase F: EagleZhen permission, load and smoke tests, security review, evidence doc"
    status: pending
isProject: false
---

# AutoCUSIS: agentic CUHK course planner

## Stop point: restructure first

The repo is built as a single-purpose detector. Root `AGENTS.md` states that the app talks only to the inference service and Supabase, and `pnpm verify` covers only `@vibechecker/web`. AutoCUSIS needs its own app, data, agent runtime and privacy rules. Adding it as a feature would break those rules. So Phase A is a restructure with no behaviour change, written up as RFC 007.

RFC numbers are allocated in [docs/rfcs/README.md](docs/rfcs/README.md); AutoCUSIS holds 007 and 008.

## Decisions taken

- Separate app `apps/autocusis` on its own subdomain. It shares the Supabase project (same users, separate `cusis` schema) but has its own cookies, secrets and `AGENTS.md`.
- Planner only. No CUSIS credentials and no automated actions. Tools carry an approval flag, which leaves room for approval-gated actions later.
- Scope is the degree audit: one-term timetables, multi-term sequencing, and checking against programme requirements.
- Catalog: ingest EagleZhen's published JSON, pinned to a commit, into our own versioned snapshots. Get EagleZhen's permission and credit the project. Copy no AGPL code; reimplement all logic from the data and from CUHK conventions.
- Model: the official DeepSeek API, with disclosure and consent, and identifiers stripped before sending.
- Access: signed-in users only, with Turnstile and per-user token budgets.
- Pilot: Computer Science, AIST and Chinese Language and Literature for the 2025-26 and 2026-27 intakes, plus university core and one college's general education. Statistics is a stretch goal.
- Completed courses are pasted or typed. The parser extracts codes, and the student confirms them before they're stored.

## Core principle

The language model handles conversation and translation only. Deterministic code owns every fact and every feasibility verdict.

```mermaid
flowchart LR
  Student --> ChatRoute["apps/autocusis /api/chat"]
  ChatRoute --> Admission["Admission: auth, Turnstile, lease, token budget"]
  Admission --> Runner["Turn runner: ToolLoopAgent on DeepSeek, strict tools"]
  Runner --> Tools["Typed tools"]
  Tools --> Catalog["cusis-catalog: snapshot in Postgres"]
  Tools --> Reqs["cusis-requirements: versioned programme rules"]
  Tools --> Solver["cusis-solver: pure TS search and audit"]
  Runner --> Guard["Output guard: every course code checked against the snapshot"]
  Guard --> Student
  Ingest["Scheduled ingest: EagleZhen JSON at a pinned SHA"] --> Catalog
```

## Phase A: multi-product monorepo (RFC 007, no behaviour change)

- Split `AGENTS.md`:
  - Root: shared toolchain, verification commands and a product map.
  - Detector rules: keep their text and scope them to `apps/web`, `engine`, `services/inference` and `eval`.
  - New `apps/autocusis/AGENTS.md`.
- Extract the server primitives now used by both apps into `packages/server-kit`: `env`, `equal`, `readBody`, `verifyTurnstile` (with a generic `action`), signed device identity, `viewer`, `sameOrigin` and `privateJson`. Their current homes are [apps/web/lib/server/security.ts](apps/web/lib/server/security.ts) and [apps/web/lib/server/auth.ts](apps/web/lib/server/auth.ts).
- Make root `pnpm verify` cover every app and package, and add autocusis jobs to `.github/workflows`.
- Gate: the existing web tests, the 13 Playwright tests, `uv run pytest` and `pnpm verify` all pass unchanged.

## Phase B: catalog (`packages/cusis-catalog`)

- Zod schema for EagleZhen's `schema_version: 3` file format. Refuse any other version.
- Normalise into typed records:
  - Courses, with units as `{min, max}`.
  - Sections, parsed from `<label>-<COMP> (<classNbr>)` into cohort, component and class number, with cohort pairing rules.
  - Meetings: weekday, start and end minutes, and actual date sets, so meetings held only in some weeks are compared correctly.
  - Seat availability.
- Prerequisite parser: turns `enrollment_requirement` text into an expression tree (AND, OR, equivalents, exclusions, programme conditions). Any fragment it can't parse becomes an `unparsed` node and is reported as "check manually", never guessed. Publish a coverage report showing the percentage parsed per subject.
- Ingest script (`ops/cusis/ingest`):
  - Fetch files at a pinned GitHub commit SHA.
  - Load them into `cusis.*` tables in one transaction under a `snapshot_id`, then switch the current-snapshot pointer.
  - Record EagleZhen's SHA and `_scraped_at` time.
  - Run weekly through GitHub Actions or on demand. Keep every snapshot, so we accumulate our own offering history.
- Migration `supabase/migrations/*_cusis_catalog.sql`:
  - Catalog tables, readable by authenticated users, with trigram search on code, title and instructor.
  - The pattern follows [supabase/migrations/20261122011808_phase_two_accounts.sql](supabase/migrations/20261122011808_phase_two_accounts.sql).

## Phase C: requirements and solver

`**packages/cusis-requirements**`

- A typed rule format:
  - `allOf` / `anyOf` / `course`
  - `equivalent` (for example ENGG1110 or ESTR1002)
  - `chooseUnits` over a list or pattern (for example ECON at 3000 level or above)
  - Unit caps, exclusions and double-counting rules
- One file per programme and intake under `data/cusis/requirements/<intake>/<programme>.json`. Each rule carries a `source` URL and page, plus `verifiedBy` and `verifiedAt`.
- Authoring: an offline DeepSeek-assisted draft from the handbook or PDF text, then a human-reviewed diff. The Chinese Language and Literature files are reviewed by the Chinese Literature researcher. Files marked unverified never reach production.

`**packages/cusis-solver**` (pure functions, no I/O, deterministic)

- Term timetable:
  - Backtracking search: the most constrained course is placed first, and branch-and-bound on weighted soft preferences prunes the rest.
  - Respects cohort pairing, hard constraints (blocked times, days off, maximum hours per day) and soft preferences.
  - Returns the top k distinct timetables. If none exists, it returns a minimal set of conflicting constraints so the agent can explain why.
- Multi-term plan:
  - Respects prerequisite chains and per-term unit limits from a sourced policy file.
  - Uses offering terms known from the catalog. Future terms are estimated from snapshot history and labelled `estimated`.
- Degree audit: evaluates the rule tree against completed and planned courses, giving satisfied, remaining and at-risk items, each with its source citation.
- Gates:
  - Property tests (fast-check): no returned plan has a conflict or a missing prerequisite.
  - Fixture students per pilot programme.
  - p95 under 500 ms for a term solve and under 3 s for a degree plan.
  - If these gates fail, fall back to a CP-SAT solver service; record the decision in RFC 008.

## Phase D: agent runtime (`apps/autocusis/lib/agent`)

**Model**

- `ToolLoopAgent` from AI SDK 6 with `@ai-sdk/deepseek` at the `https://api.deepseek.com/beta` base URL.
- Every tool is `strict: true`, with all properties required and no additional properties.
- Model from env, defaulting to `deepseek-v4-flash`.
- `stopWhen: stepCountIs(8)`.

**Tools** (small and typed; results are compact for the model, full detail goes to the UI)

- Read-only: `search_courses`, `get_course`, `solve_term`, `plan_degree`, `audit_progress`, `explain_requirement`.
- Writes, requiring the student's approval: `update_profile` (programme, intake, college, completed courses), `set_constraints`, `save_plan`.
- `prepareStep` limits which tools are active by conversation state. For example, `plan_degree` is available only once programme and intake are known.
- There is no web or URL tool. Catalog text is treated as data.

**Output guard**

- Every course code in the assistant's text is checked against the snapshot. Unknown codes are flagged in the UI and counted as evaluation failures.

**Concurrency**

- One turn at a time per conversation, enforced by `cusis.claim_turn()` (a compare-and-set lease with expiry). A second tab gets `409 turn_in_progress`.
- At most two active turns per user. A global active-lease cap set below DeepSeek's account limit.
- A turn ID from the client makes retries idempotent. The request's abort signal cancels the model call.
- On HTTP 429, retry with jitter up to N times, then return `busy`.
- DeepSeek's `user_id` field is set to an HMAC of the user ID.

**Budgets**

- `cusis.consume_tokens()` reserves an estimate before the turn and reconciles it with actual usage afterwards.

**Future-proofing**

- The runner exposes `runTurn(conversation, input, signal): AsyncIterable<TurnEvent>`. `WorkflowAgent` can later replace it for durable, approval-gated CUSIS actions without touching the tools.

**Evaluation**

- About 50 scripted scenarios: constraint extraction, tool choice, infeasible requests, off-topic refusal and invented course codes.
- Offline runs use the AI SDK mock model. A small budgeted real-DeepSeek run happens nightly.

## Phase E: app and privacy (RFC 008)

**Interface**

- Chat beside a plan panel: timetable, term plan and requirement tree, with constraint chips the student can remove.
- English and zh-HK via next-intl. Keyboard access, non-colour cues and reduced motion, matching the detector.
- Run the design-grounding pass (Inspo, Mobbin, 21st.dev) while keeping the tokens in [docs/design/DESIGN.md](docs/design/DESIGN.md).

**Consent and data minimisation**

- First-use consent records its version and time. It states that DeepSeek processes conversation content in mainland China.
- A deterministic redaction step removes HKID, student-ID, email and phone patterns before anything is sent.

**Storage and logging**

- Messages are encrypted at rest using the envelope pattern in [apps/web/lib/server/envelope.ts](apps/web/lib/server/envelope.ts).
- Row-level security on every `cusis` table.
- Conversations expire after 30 days and can be deleted. The profile persists until the student deletes it.
- No message content in logs or Sentry; usage records keep only token counts.

**Other**

- Privacy pages in both languages.
- An attribution line with the catalog's data date.

## Phase F: launch readiness

- Written permission from EagleZhen.
- A load test: 50 simulated users against the mock model, checking leases, budgets and 429 handling.
- A real-model smoke test.
- A security review of the branch.
- Evidence recorded in `docs/plans/autocusis-evidence.md`.

## Open items to settle during the work

- Which college's general education to pilot. Default: the college of the first testers.
- The subdomain name, and adding it to Supabase's redirect URLs.