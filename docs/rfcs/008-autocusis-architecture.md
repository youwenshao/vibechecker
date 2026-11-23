# RFC-008 · AutoCUSIS architecture

AutoCUSIS is a signed-in planner for CUHK students. It produces one-term timetables, multi-term plans and degree audits. Students confirm courses extracted from pasted or typed text before the app saves them. They continue to enrol through CUSIS using their own account. AutoCUSIS accepts course codes and planner preferences and has zero CUSIS credential or enrolment integrations.

The pilot covers Computer Science, Artificial Intelligence: Systems and Technologies, and Chinese Language and Literature for the 2025–26 and 2026–27 intakes. It includes the university core and general education for one college. Statistics is a stretch goal.

```mermaid
flowchart LR
  Student --> Admission["Chat route and admission"]
  Admission --> Runner["Turn runner and DeepSeek"]
  Runner --> Tools["Typed tools"]
  Tools --> Catalog["Catalog snapshot"]
  Tools --> Rules["Reviewed requirement rules"]
  Tools --> Solver["Deterministic solver and audit"]
  Runner --> Guard["Course-code verification"]
  Guard --> Student
  Ingest["Ingest at a pinned commit"] --> Catalog
```

## Phase B · Catalog

`packages/cusis-catalog` validates EagleZhen's JSON with Zod and accepts only schema version 3. It normalises course unit ranges, seat availability, section labels of the form `<label>-<COMP> (<classNbr>)` and component pairing. Meetings carry a weekday, start and end minutes, and the actual dates on which they occur. Two meetings overlap only when their times and dates intersect.

The prerequisite parser represents AND, OR, equivalents, exclusions and programme conditions in a typed expression tree. Retain unmatched fragments as `unparsed` and report them as “check manually.” Publish per-subject coverage with counts and the share of requirement texts fully parsed.

`ops/cusis/ingest` fetches the published JSON at a pinned Git commit. It validates the files before writing and loads the snapshot with its SHA and scrape time in one transaction. The current pointer moves after all rows are written and old snapshots remain available for history. Retries for an imported SHA reuse the existing snapshot. Run weekly and on demand. Expose authenticated reads through `cusis` with RLS and trigram search on course code, title and instructor. Credit EagleZhen and show the snapshot's data date. Implement catalog logic independently from the published data format and CUHK conventions. [EagleZhen upstream](https://github.com/EagleZhen/another-cuhk-course-planner) · [CUHK timetable guidance](https://www.res.cuhk.edu.hk/undergraduate-students/teaching-timetable/check-teaching-timetable-information-on-cusis/)

The initial snapshot covers the 2026–27 timetable and v3 catalog-only records. The 2025–26 timetable at that commit uses schema v1. [Ingest runbook](../../ops/cusis/ingest/README.md) · [Prerequisite coverage](../plans/autocusis-prerequisite-coverage.md)

## Phase C · Requirements and solver

`packages/cusis-requirements` defines `allOf`, `anyOf`, `course`, `equivalent` and `chooseUnits` rules. Unit rules may match a list or a subject and level pattern. Represent caps, exclusions and limits on counting a course toward multiple requirements explicitly. Version programme rules by intake under `data/cusis/requirements/<intake>/<programme>.json`. Each rule includes the official source URL and page, `verifiedBy` and `verifiedAt`. An offline authoring pass may use DeepSeek to draft rules from the published handbook text. Human reviewers approve the diff against the handbook. The Chinese Literature researcher reviews the Chinese Language and Literature rules. Production only loads reviewed rules.

`packages/cusis-solver` takes typed inputs and returns repeatable results without network or database access.

| Operation | Result |
| --- | --- |
| Term timetable | Use backtracking ordered by the most constrained course and branch-and-bound for weighted preferences. Enforce cohort pairing, real-date conflicts, blocked times, days off and maximum daily hours. Return the top `k` distinct results with a stable tie-break, or a minimal conflicting constraint set. |
| Multi-term plan | Schedule prerequisite chains under sourced term unit limits. Label future offerings inferred from snapshot history as estimated and surface unknown prerequisite decisions for manual review. |
| Degree audit | Evaluate completed and planned courses against the reviewed rules. Identify satisfied, remaining and at-risk items with citations. |

Use fast-check to verify that returned plans have zero timetable conflicts and satisfy all known prerequisites. Cover each pilot programme with fixture students. The latency gates are p95 under 500 ms for a term solve and under 3 s for a degree plan. If the TypeScript solver misses those gates, fall back to a CP-SAT service and record the decision here.

Phase C uses New Asia College as the pilot college for fixtures and keeps the intake rule files in draft review. The TypeScript solvers use the pinned catalog for the measured gates. [Rule data and review status](../../data/cusis/requirements/README.md) · [Solver inputs and results](../../packages/cusis-solver/README.md) · [Latency evidence](../plans/autocusis-evidence.md#phase-c--requirements-and-solver)

## Phase D · Turn runner and tools

`apps/autocusis/lib/agent` exposes `runTurn(conversation, input, signal): AsyncIterable<TurnEvent>`. The model handles conversation and translates preferences into typed input. Catalog, requirements and solver results determine facts, feasibility and the structured data rendered in the plan panel.

Use AI SDK 6 `ToolLoopAgent` with `@ai-sdk/deepseek`, `https://api.deepseek.com/beta` and `stopWhen: stepCountIs(8)`. Read the model ID from the environment with `deepseek-flash` as the default. DeepSeek routes the older `deepseek-v4-flash` ID from the architecture plan to the current Flash model. At implementation time, pin an SDK and provider version that serialise `strict: true` for every function and the HMAC-derived pseudonym into the provider's `user_id` field. Check the outgoing request in the mock harness. Each tool schema requires all fields and disallows additional properties. [AI SDK agent](https://ai-sdk.dev/docs/reference/ai-sdk-core/tool-loop-agent) · [AI SDK DeepSeek provider](https://ai-sdk.dev/providers/ai-sdk-providers/deepseek) · [DeepSeek model IDs](https://api-docs.deepseek.com/quick_start/pricing/) · [Strict tools](https://api-docs.deepseek.com/guides/tool_calls/) · [User isolation](https://api-docs.deepseek.com/quick_start/rate_limit/)

| Access | Tools |
| --- | --- |
| Read-only | `search_courses`, `get_course`, `solve_term`, `plan_degree`, `audit_progress`, `explain_requirement` |
| Student approval | `update_profile`, `set_constraints`, `save_plan` |

`prepareStep` exposes tools whose required context is known. For example, a degree plan requires a programme and intake. A write requires approval and produces a proposal tied to the user, conversation, tool and exact arguments. End the model turn when it reaches the approval boundary. The server checks ownership and the pending proposal in the later approval request and applies it once. Provider tools are limited to the table above. The agent treats catalog text as data and declines off-topic requests.

Give the model compact tool results and send full structured results separately to the UI. Check every course code in completed assistant text against the turn's pinned snapshot before rendering it as a verified reference. Display unknown codes with an explicit marker and count those outputs as evaluation failures.

### Admission, retries and token accounting

Validate the origin, signed-in owner, active consent and Turnstile before a new model turn. `cusis.claim_turn()` claims a compare-and-set lease with expiry in one transaction. It enforces one active turn per conversation, two per user and a configurable global limit below the DeepSeek account limit. A competing turn in the same conversation receives `409 turn_in_progress`. Key accepted turns by conversation and client turn ID so reconnects and retries resolve the existing turn without additional model calls or writes. Only the active lease holder can settle the turn. Renew or bound leases so another caller can safely recover when a worker disappears.

`cusis.consume_tokens()` reserves an estimate before the turn and reconciles it once with actual usage afterward. Reservations count toward the user's limit across simultaneous requests. Handle abort and provider errors through the same lease and budget settlement path. Forward cancellation to the model request. Bound HTTP 429 retries with jitter within the request's time budget, then return `busy`. Use a planner-specific server secret for the provider pseudonym.

Test about 50 scripted scenarios with the AI SDK mock, covering constraint extraction, tool choice, infeasibility, off-topic refusal and invented course codes. Run a small budgeted real-model suite nightly. Keep the turn and tool contracts independent of the runtime so a future workflow can implement the same interface.

## Phase E · App and privacy

Deploy `apps/autocusis` on a separate origin with its own host-only authentication and device cookies and deployment secrets. Provide an English and zh-HK chat and plan panel with a timetable, term sequence, requirement tree and removable constraint chips. Use next-intl, keyboard navigation, reduced motion and non-colour cues. Use the design grounding pass and [repository design tokens](../design/DESIGN.md).

Record the consent version and timestamp before sending any conversation content to DeepSeek. The first-use notice discloses processing in mainland China. Use deterministic redaction for HKID, student ID, email and phone patterns across outgoing text, including conversation history and tool results sent to the model. Prefer structured course codes for pasted completion records and discard the raw paste after extraction. Review current Open Platform data handling before publishing the bilingual privacy pages. [DeepSeek Open Platform privacy policy](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html) · [DeepSeek Open Platform terms](https://cdn.deepseek.com/policies/en-US/deepseek-open-platform-terms-of-service.html)

Encrypt messages at rest with a planner-specific envelope key and authenticate the owner and record identifiers. Apply RLS to every `cusis` table, with owner policies for personal data and authenticated reads for published catalog data. Conversations expire after 30 days and support owner deletion. Profiles persist until the student deletes them. Keep messages and provider payloads out of logs and Sentry. Usage records keep token counts and the identifiers needed to apply quotas. [Existing envelope encryption pattern](../../apps/web/lib/server/envelope.ts)

Use browser tests to cover sign-in, both locales, consent, completed-course confirmation, write approval, verifiable plan results, deletion and accessibility.

## Phase F · Launch readiness

Record written permission from EagleZhen, the approved data provenance and attribution, the results of a 50-user mock load test for leases, budgets and 429 handling, a real-model smoke test and a branch security review. Keep the evidence in the [AutoCUSIS evidence log](../plans/autocusis-evidence.md).

Select the pilot college based on the first testers. Choose the deployment subdomain and add its explicit callback URL to Supabase Auth before launch.
