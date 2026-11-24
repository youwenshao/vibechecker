# AutoCUSIS

AutoCUSIS is a separate Next.js app with English and Hong Kong Traditional Chinese workspaces. Copy [the environment example](.env.example) to `.env.local`, apply the repository migrations, and point the planner at a catalog snapshot. Start the app with `pnpm --filter @vibechecker/autocusis dev --port 3001`. The workspace and privacy notice are available at `/en` and `/zh-HK`.

Configure Google in the shared Supabase Auth project and allow the planner's exact callback URLs for `/api/auth/callback?locale=en` and `/api/auth/callback?locale=zh-HK`. Use a planner-specific HTTPS origin and Turnstile site and secret keys. The host-only `autocusis_session` cookie keeps the planner's session separate from the detector. The server checks the widget's hostname and its `autocusis_auth` or `autocusis_turn` action.

## History and profile

The workspace records the version and time of DeepSeek consent. Users can review and withdraw consent in Manage data. The separate privacy pages explain what the planner sends to DeepSeek for processing in mainland China.

The server encrypts each completed turn with a fresh AES-256-GCM data key. It wraps the data key with the planner's dedicated key and authenticates the account, conversation, and turn IDs. History, token settlement, and any proposal commit together. RLS limits conversation metadata to its owner, and history decryption runs on the server after sign-in and ownership checks.

Chats expire after 30 days. Manage data lets the student delete one or all chats and their saved plans, or delete the profile and constraints separately. The hourly cleanup removes expired content. Quota receipts for deleted chats survive through the UTC budget day.

## Agent interface

`createAutoCusisAgent({ getAccessToken })` is the server entry point. Pass the access token from the planner's Supabase session. The runner validates the request origin and Supabase account, then checks the conversation owner, current consent and Turnstile. Create conversations and record the student's explicit consent through the same server entry point.

Call `runTurn(conversation, { requestId, text, turnstileToken }, signal)` with the request's cancellation signal. Use a fresh request ID for each new turn and reuse it on retries. A retry returns the saved status and any pending proposal without consuming the original Turnstile token again. The optional history argument takes a short sequence of messages from the server's conversation history.

Use the `result` events to render catalog and solver data. The `text` event arrives after the runner has checked its course references against the turn's catalog snapshot. Each reference has offsets into the returned text and a `known` flag. Mark unknown references explicitly in the UI. Use the structured results for timetable, audit and feasibility claims.

An `approval` event contains a proposal ID and its exact arguments for student review. Send only `{ proposalId, approved }` to `decide` after the student acts. A saved plan uses the structured solver result from the turn. Pending proposals expire after 15 minutes and become stale when the underlying planner state changes.

## Server configuration

| Variable | Purpose |
| --- | --- |
| `AUTOCUSIS_ORIGIN` | Planner origin used for request validation and the Turnstile hostname |
| `AUTOCUSIS_SUPABASE_URL`, `AUTOCUSIS_SUPABASE_SECRET_KEY` | Server-only access to the shared Supabase project and `cusis` schema |
| `AUTOCUSIS_SUPABASE_PUBLISHABLE_KEY` | Supabase Auth key for the planner session client |
| `AUTOCUSIS_CONSENT_VERSION` | Active DeepSeek consent notice version |
| `AUTOCUSIS_TURNSTILE_SITE_KEY`, `AUTOCUSIS_TURNSTILE_SECRET` | Planner challenge keys for sign-in and chat |
| `AUTOCUSIS_HISTORY_KEK` | Base64 encoding of 32 random bytes for wrapping history keys. Keep the key available for the lifetime of its history. |
| `AUTOCUSIS_DEEPSEEK_API_KEY`, `AUTOCUSIS_DEEPSEEK_USER_SECRET` | Provider credential and a separate HMAC secret of at least 32 bytes |
| `AUTOCUSIS_DEEPSEEK_MODEL` | Optional model override. The default is `deepseek-flash`. |
| `AUTOCUSIS_GLOBAL_TURN_LIMIT` | Shared active turn cap. Set it below the account's provider concurrency limit. |
| `AUTOCUSIS_UNVERIFIED_BETA` | Set to `1` to show the bilingual beta disclosure and allow draft requirements with unverified labels. Other deployments require reviewed degree rules. |
| `AUTOCUSIS_DAILY_TOKEN_LIMIT` | Per-user token budget on a UTC day. The default covers two simultaneous maximum reservations. |
| `NEXT_PUBLIC_CORRESPONDING_SOURCE_URL` | Public HTTPS source archive or immutable repository link for the deployed revision. Set at build time for the AGPL source offer. |

The model runs for up to eight steps and can retry a 429 at most twice per request within the turn deadline. A turn reserves capacity before generation and reconciles reported usage after settling. Missing provider usage leaves the reservation charged for the admission day. Degree tools require human-reviewed rule sets by default.

## Evaluation

Run `pnpm --filter @vibechecker/autocusis eval:mock` for the offline SDK scenarios and outgoing DeepSeek request checks. The [database CI job](../../.github/workflows/phase-zero.yml) runs the lease, budget and proposal tests against disposable Supabase Postgres after staging a catalog fixture.

With Docker running and Chromium available, run `pnpm --filter @vibechecker/autocusis e2e`. If needed, install the browser with `pnpm --filter @vibechecker/autocusis exec playwright install chromium`. The suite starts disposable Supabase Postgres and PostgREST, uses local OAuth, Turnstile, and model fixtures, and runs axe against the planner and both privacy notices.

Run `pnpm --filter @vibechecker/autocusis load:mock` for the 50-user runner load test. It uses local Supabase Postgres and PostgREST with a mocked DeepSeek transport.

The [nightly workflow](../../.github/workflows/autocusis-live-eval.yml) runs three synthetic scenarios when the repository variable `AUTOCUSIS_RUN_LIVE_EVAL` is set to `1` and the repository secret `AUTOCUSIS_EVAL_DEEPSEEK_API_KEY` is configured. It caps each run at six provider requests, 64,000 request bytes and 768 output tokens per request.
