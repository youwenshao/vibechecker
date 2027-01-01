# RFC-011 · Steering research workspace

This RFC defines the architecture boundary, data discipline, compute controls and graduation path for the steering, detection and attribution research package `research/steer` (Python module `vibechecker_steer`). It records the engineering decisions behind the [research agenda](../research/agenda.md).

## 1. Package boundary and dependency direction

`research/steer` is a separate `uv` workspace member added to the root [pyproject.toml](../../pyproject.toml). Dependencies point strictly one way:

- `research/steer` imports `vibechecker_engine` only for scoring (`QuickEngine`, `DeepEngine`, `PairExtractor`, closed-form statistics and `weight_manifest`).
- `research/steer` imports `vibechecker_eval` only through its explicit corpus-access API (`vibechecker_eval.research_access.eligible_research_examples`) and baseline scorer (`RobertaBaseline`).
- Nothing in `engine`, `eval`, `services/inference`, `packages/*` or `apps/*` imports `vibechecker_steer`.
- `LMBackend` and `PairBackend` in [base.py](../../engine/src/vibechecker_engine/backends/base.py) stay unchanged. Scoring needs only token and pair statistics, so residual access stays inside the research seam.

## 2. Residual-stream seam (MLX only)

`vibechecker_steer.residual` runs `mlx_lm` decoder blocks in an explicit loop over `embed_tokens`, `layers` and `norm`, following the pattern in [falcon.py](../../engine/src/vibechecker_engine/backends/falcon.py), with per-layer read and edit hooks, KV cache propagation, batched padding masks, and a qwen2/llama attention-probability adapter for RQ4 attribution.

- Both the M6 (`mlx-metal-q4`) and the RTX 5090 workstation (`mlx-cuda-q4` and `mlx-cuda-bf16`) run this single MLX implementation. That keeps numerics aligned with `engine` scoring and avoids maintaining two intervention stacks and a cross-framework parity suite.
- PyTorch is confined to optional external baselines that have no MLX port (such as DIPPER) and the engine's existing ModernBERT encoder.
- **Alternatives rejected:** `pyvene`, `NNsight` and `TransformerLens` on PyTorch. They have mature hook ecosystems, but adding a PyTorch causal-LM path for bf16 while keeping an MLX path for 4-bit deployment would double maintenance and introduce cross-runtime numerical drift between the precision conditions.

## 3. Pinned model copies and memory caps

Research runs on separately pinned model copies specified in `research/steer/pins.yaml` and verified by SHA-256 through `engine`'s `weight_manifest`. The serving artifacts and their directories are never modified.

- Qwen2.5-7B bf16: `Qwen/Qwen2.5-7B@d1497293...` and `Qwen/Qwen2.5-7B-Instruct@a09a3545...`.
- Qwen2.5-7B 4-bit: `mlx-community/Qwen2.5-7B-4bit@fd815ff0...` and `mlx-community/Qwen2.5-7B-Instruct-4bit@c26a38f6...`, checked byte-for-byte against Deep v4's pair digests (`7a2b3628...` and `86110f36...`).
- CPU/unit fixtures: `HuggingFaceTB/SmolLM2-135M` pair from [smoke_smol.py](../../engine/tools/smoke_smol.py) and synthetic Llama configs as in `engine/tests`.
- Memory caps: 18 GiB on Metal (`mx.set_memory_limit(18 * 1024**3)`), matching [RFC-003](003-models-and-memory.md); set explicitly on CUDA (default 23 GiB on the 32 GiB RTX 5090 so one 14–15 GiB bf16 model fits cleanly with KV cache and gradients).

## 4. Research cache and raw-text rules

Raw human prefixes, contrastive pairs, generated continuations and rating texts live only in the git-ignored local research cache (`research/steer/.cache`, content-addressed by SHA-256).

- Logs, window receipts, direction manifests, preregistration freezes and committed reports under `research/steer/reports/` hold only numeric metrics, hex digests, timestamps, hardware metadata and enumerated codes.
- A schema-validated report writer rejects arbitrary free-text fields before writing.
- Research text never enters Supabase, Cloudflare R2, production logs or detector training stores. Cache transfer between the M6 and the RTX uses `rsync` over the tailnet.

## 5. Eval corpus access API

Corpus exclusion logic stays in `eval` in a single tested public function, `vibechecker_eval.research_access.eligible_research_examples`. It enforces:

1. Only `train` and `calibration` splits are eligible; `test` (validation, final test fold, and the 512-pair prospective audit reservation) is never yielded.
2. Groups linked by `human_source_aliases` are excluded.
3. Any document or source-group hash appearing in [prospective-audit-reservation.json](../../eval/reports/phase-1/prospective-audit-reservation.json) is excluded as an extra guard.
4. All `raid` and `persuade` human rows in `calibration` are excluded, forming a strict superset of the withheld specificity controls whose row IDs live in private SQLite storage.

## 6. Development and confirmatory separation

The eligible prefix pool is partitioned deterministically into `development` and `confirmatory` buckets by salted SHA-256 of the source group.

- Pilots, hyperparameter exploration and tooling verification consume only `development` prefixes.
- Confirmatory runners require a frozen canonical-JSON manifest whose SHA-256 digest matches a committed preregistration record under `docs/research/preregistration/`, and refuse to execute otherwise.

## 7. Machine windows

Both research hosts are shared with other workloads, so GPU and Metal runs go through `ops/windows.py` adapters:

- **M6 (`ops/m6/research_window.py`):** acquires a host `flock`, verifies `system/hk.beatad.px-backup` is healthy, boots out `io.vibechecker.inference`, installs a dead-man guard LaunchAgent (default 4 hours), runs the command, bootstraps `io.vibechecker.inference`, runs `ops/m6/probe.py --wait`, confirms a fresh heartbeat via `heartbeatAgeSeconds` on `/v1/health`, and re-checks beat-ad. Production has no fallback URL, so vibechecker.io reports both engines busy during a window.
- **RTX 5090 (`ops/rtx/gpu_window.py`):** acquires a host `flock`, schedules a transient `systemd-run --on-active` dead-man unpause timer, pauses only `beat-ad-beta-backup-1`, logs pause and restore timestamps in the [Phase 1.1 hardware receipt](../../eval/reports/phase-1/phase-1.1/hardware.json) format, restores on exit or failure, and verifies the container is running and unpaused.
- Phase 1.2 runs share the same lock so research and calibration jobs never contend on a host.
- Modal remains on hold as backup only.

## 8. Dual-use policy

- Signature ablation is research-only and is never exposed in any user-facing service. Any future writing service (allocated its own RFC in [docs/rfcs/README.md](README.md) after Study 1) loads only vetted style directions and must state how it excludes the alignment signature.
- Red-team findings are published together with defensive results, and third-party detector maintainers are notified before preprint release if evaluated.

## 9. Report schema and graduation path

Every study report records `schema_version`, `backend` (`mlx-metal-q4`, `mlx-cuda-q4`, `mlx-cuda-bf16` or `mlx-cpu`), `code_revision`, model revisions and SHA-256 digests, manifest digest, seeds, wall-clock duration, and strictly typed aggregate metrics. Results from different backends are reported separately and never pooled.

If RQ2 produces a candidate detection feature that passes the [RFC-004](004-calibration-and-uncertainty.md) subgroup gates on fresh human essays, its extraction is reimplemented inside `engine` behind a new artifact version, tested for Metal/CUDA numerical parity, and fitted and gated through `eval`'s release process. `engine` never imports `research/steer`.
