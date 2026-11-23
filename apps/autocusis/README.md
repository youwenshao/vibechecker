# AutoCUSIS agent

`createAutoCusisAgent({ getAccessToken })` is the server entry point. Pass the access token from the planner's Supabase session. The runner validates the request origin and Supabase account, then checks the conversation owner, current consent and Turnstile. Create conversations and record the student's explicit consent through the same server entry point.

Call `runTurn(conversation, { requestId, text, turnstileToken }, signal)` with the request's cancellation signal. Use a fresh request ID for each new turn and reuse it on retries. A retry returns the saved status and any pending proposal without consuming the original Turnstile token again. The optional history argument takes a short sequence of messages from the server's conversation history.

Use the `result` events to render catalog and solver data. The `text` event arrives after the runner has checked its course references against the turn's catalog snapshot. Each reference has offsets into the returned text and a `known` flag. Mark unknown references explicitly in the UI. Use the structured results for timetable, audit and feasibility claims.

An `approval` event contains a proposal ID and its exact arguments for student review. Send only `{ proposalId, approved }` to `decide` after the student acts. A saved plan uses the structured solver result from the turn. Pending proposals expire after 15 minutes and become stale when the underlying planner state changes.

## Server configuration

| Variable | Purpose |
| --- | --- |
| `AUTOCUSIS_ORIGIN` | Planner origin used for request validation and the Turnstile hostname |
| `AUTOCUSIS_SUPABASE_URL`, `AUTOCUSIS_SUPABASE_SECRET_KEY` | Server-only access to the shared Supabase project and `cusis` schema |
| `AUTOCUSIS_CONSENT_VERSION` | Active DeepSeek consent notice version |
| `AUTOCUSIS_TURNSTILE_SECRET` | Planner challenge secret for the `autocusis_turn` action |
| `AUTOCUSIS_DEEPSEEK_API_KEY`, `AUTOCUSIS_DEEPSEEK_USER_SECRET` | Provider credential and a separate HMAC secret of at least 32 bytes |
| `AUTOCUSIS_DEEPSEEK_MODEL` | Optional model override. The default is `deepseek-flash`. |
| `AUTOCUSIS_GLOBAL_TURN_LIMIT` | Shared active turn cap. Set it below the account's provider concurrency limit. |
| `AUTOCUSIS_DAILY_TOKEN_LIMIT` | Per-user token budget on a UTC day. The default covers two simultaneous maximum reservations. |

The model runs for up to eight steps and can retry a 429 at most twice per request within the turn deadline. A turn reserves capacity before generation and reconciles reported usage after settling. Missing provider usage leaves the reservation charged for the admission day. Production degree tools require human-reviewed rule sets.

## Evaluation

Run `pnpm --filter @vibechecker/autocusis eval:mock` for the offline SDK scenarios and outgoing DeepSeek request checks. The [database CI job](../../.github/workflows/phase-zero.yml) runs the lease, budget and proposal tests against disposable Supabase Postgres after staging a catalog fixture.

The [nightly workflow](../../.github/workflows/autocusis-live-eval.yml) runs three synthetic scenarios when the repository variable `AUTOCUSIS_RUN_LIVE_EVAL` is set to `1` and the repository secret `AUTOCUSIS_EVAL_DEEPSEEK_API_KEY` is configured. It caps each run at six provider requests, 64,000 request bytes and 768 output tokens per request.
