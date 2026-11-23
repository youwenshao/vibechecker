# VibeChecker monorepo

Work from the repository root with Node 24, pnpm 10.30.2 and Python 3.12 via uv.

- VibeChecker detector owns `apps/web`, `packages/contracts`, `engine`, `services/inference` and `eval`.
- AutoCUSIS owns `apps/autocusis` and the planned `cusis-*` packages.
- `packages/server-kit` holds shared server primitives. Each app owns its deployment, secrets and product policy.

Run `pnpm verify` for the JavaScript workspace and `uv run pytest` for Python. Follow the product instructions for browser tests and release gates.
