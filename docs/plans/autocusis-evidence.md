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
