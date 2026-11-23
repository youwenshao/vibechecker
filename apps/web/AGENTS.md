# VibeChecker detector web app

Read the Phase 0 plan in docs/plans before changing the Quick path.

- The Next.js app talks only to the inference service and Supabase. Every success, refusal and error path must keep essay contents out of server-side persistence and logs.
- Run `pnpm verify`, `uv run pytest` and `pnpm --filter @vibechecker/web e2e`.
- Display the interval, score explanation, detector limitations and the exact caution on every result. The held-out report determines release eligibility.
