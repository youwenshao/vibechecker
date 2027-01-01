---
name: Steering research infrastructure
overview: Consolidate RFC numbering into one index, then write RFC 011 for the research workspace. Next, build the research package (`research/steer`), a tested eval API for corpus access, machine-window controllers for the M6 and the RTX, and file-format tooling for the Chinese strand. Then run development pilots on both machines and draft an English-first Study 1 preregistration. Confirmatory runs, RQ2's human-side evaluation, RQ3 and the writing service wait for fresh human text, the Chinese register and the filed preregistration.
todos:
  - id: rfc-index
    content: Create docs/rfcs/README.md, allocate the numbers (retire 001 and 002; AutoCUSIS 007 and 008; lectures 009 and 010; research 011) and update the master, lecture and AutoCUSIS plan references and the agenda's numbering section
    status: completed
  - id: rfc-011
    content: Write docs/rfcs/011-research-workspace.md, add the AGENTS.md ownership line, and update the agenda's compute section (MLX-CUDA bf16), boundary summary and timeline
    status: completed
  - id: eval-access
    content: Add eval research_access.eligible_research_examples with the exclusions (test split, aliases, prospective hashes, RAID and PERSUADE calibration humans) and synthetic tests
    status: completed
  - id: scaffold
    content: "Scaffold research/steer: workspace member, extras, CI step, model pins with fetch and verify, research cache, schema-guarded report writer, CLI skeleton"
    status: completed
  - id: residual
    content: Build the MLX residual seam (explicit layer loop, read and edit hooks, KV cache, batching, attention-probability adapter), interventions and seeded generation, with equivalence and property tests
    status: completed
  - id: directions-scoring
    content: Implement the directions (signature, CAA, random controls, A3S) with manifests, scoring adapters (Quick, Deep, closed forms, RoBERTa), the humanizer and DIPPER baselines, and the judge harness
    status: completed
  - id: attribution-study
    content: Implement RQ4 attribution (segmenter, causal KL, integrated gradients, attention and rollout, self-report) and the study layer (development and confirmatory pool, manifests, freeze and preregistration guard, runners)
    status: completed
  - id: zh-tooling
    content: Build the research registry, contrastive-pair and rating formats with validators (OpenCC script check, overlap check), blind packets, Krippendorff's alpha, the memorization check and the researcher README
    status: completed
  - id: ops-windows
    content: Build ops/windows.py core, the M6 launchd adapter with a guard agent, the RTX docker adapter with a dead-man timer, and heartbeatAgeSeconds in /v1/health with updated probes and tests
    status: completed
  - id: pilots
    content: "Run the development pilots in windows: verify digests, residual parity, signature stability across precisions and backends, ablation effect on Deep and baselines, attribution latency; numeric reports only"
    status: completed
  - id: prereg-draft
    content: Draft the English-first Study 1 preregistration with a frozen manifest, margins, judge and power analysis; list the deferred amendments
    status: completed
  - id: verify
    content: Run pnpm verify, uv run pytest, the web e2e tests, the research hardware tests on the M6 and RTX, and the bibliography coverage check
    status: completed
isProject: false
---

# Steering research infrastructure

## What we can and cannot do yet

The existing English corpora supply human prefixes. Those are enough to estimate directions, run the RQ1 attack on Deep and the baselines (the primary outcome scores generated text only) and run RQ4 in English. They also support the bf16-vs-4-bit and Metal-vs-CUDA checks.

Fresh human text blocks three things. RQ1's AUROC secondary outcome and RQ2's human-side gates, including the ESL check, need fresh human English essays. RQ3 needs the register and the Chinese corpora. So this build delivers the infrastructure, development pilots and an English-first preregistration draft. Confirmatory runs start only after that draft is approved and filed.

Decisions taken:

- MLX only, on Metal and MLX-CUDA, with PyTorch only for DIPPER.
- A tested eval API for corpus access.
- Formats and a CLI for the Chinese strand.
- M6 windows at any time, with a 4-hour guard.
- Infrastructure, then pilots, then the preregistration draft.

## 1. RFC numbering, consolidated

Create [docs/rfcs/README.md](docs/rfcs/README.md) as the only place numbers are allocated. A number is taken by adding its row there first. Numbers are never reused.

- **001, 002:** never written. Mark them retired; topology and the backend live in the master plan and [base.py](engine/src/vibechecker_engine/backends/base.py).
- **003 to 006:** unchanged. They're cited throughout the code and docs.
- **The master plan's 007 to 012 detector topics** (licensing, staleness, ESL ethics, home-hosting, abuse, free tier): an unnumbered backlog, numbered when written. Add a one-line note to the RFC list in [the master plan](.cursor/plans/vibechecker_master_plan_d777291b.plan.md).
- **007 and 008:** AutoCUSIS's monorepo and architecture RFCs, which its plan already claims.
- **009 and 010:** speech recognition and narrated study videos. Renumber the references in [the lecture plan](.cursor/plans/lecture_transcription_and_study_videos_0934d128.plan.md). Replace the clash note in [the AutoCUSIS plan](.cursor/plans/autocusis_architecture_plan_5e9c4b87.plan.md) with a link to the index.
- **011:** the research workspace, written now.
- **Writing service:** takes the next free number when written after Study 1. Replace the agenda's RFC-numbering section with a link to the index. The steering plan file stays untouched.

## 2. RFC 011 and the rule changes

Write [docs/rfcs/011-research-workspace.md](docs/rfcs/011-research-workspace.md). It turns the agenda's architecture boundary into a decision record covering:

- the package boundary and the direction of dependencies;
- the MLX-only residual seam, with pyvene, NNsight and TransformerLens as rejected alternatives;
- separately pinned model copies verified by digest;
- the research cache and raw-text rules;
- the eval access API;
- development and confirmatory separation;
- machine windows;
- the dual-use rules;
- the report schema;
- the graduation path into `engine`.

Related edits:

- Add one ownership line to [AGENTS.md](AGENTS.md): "research/steer owns steering research; it imports engine for scoring and eval for corpus access, and nothing imports it; raw text stays in the research cache; never read reserved eval data; never ship signature ablation."
- In [agenda.md](docs/research/agenda.md):
  - Compute: MLX-CUDA bf16 on the RTX. The backend labels become `mlx-metal-q4`, `mlx-cuda-q4` and `mlx-cuda-bf16`. Keep the pyvene and NNsight citations as alternatives considered.
  - Shorten the architecture-boundary section to a summary that links to RFC 011.
  - Timeline: an English-first preregistration, then a Chinese amendment, with fresh human text as a stated dependency.

## 3. Eval corpus access (owned by eval)

Add `eligible_research_examples(datasets, cache, *, splits=("train", "calibration"), labels=(0, 1))` in a new `eval/src/vibechecker_eval/research_access.py`. It's the single implementation of the exclusions:

- never the `test` split, which covers validation, the final fold and the prospective reservation;
- drop the `human_source_aliases` groups;
- drop any document or group hash listed in [the prospective reservation](eval/reports/phase-1/prospective-audit-reservation.json), as a guard against duplicates;
- drop all RAID and PERSUADE human rows in the calibration split. This is a strict superset of the withheld specificity controls, whose ids sit in a private SQLite file.

Tests with synthetic rows go in `eval/tests/test_research_access.py`. They check that reserved, aliased and control rows are never yielded and that the output is deterministic. Eval stays independent of the research package.

## 4. Research package `research/steer` (`vibechecker_steer`)

```mermaid
flowchart LR
  evalApi["eval: eligible_research_examples"] --> pool["Prefix pool: development or confirmatory by salted hash"]
  pins["Pinned models plus digests"] --> resid["Residual seam: explicit MLX layer loop"]
  pool --> dirs["Directions: signature, contrastive, random controls"]
  resid --> dirs
  dirs --> gen["Generation with ablate or add hooks"]
  resid --> gen
  gen --> cache["Research cache: raw text, content-addressed"]
  cache --> score["Scoring: engine Quick, Deep, closed forms; eval RoBERTa; judge"]
  cache --> attr["Attribution: causal, IG, attention, self-report"]
  score --> reports["Reports: numbers, ids, hashes only"]
  attr --> reports
```

Modules:

- **`models`:** `pins.yaml` and a fetch-and-verify step that reuses engine's `weight_manifest`.
  - Pinned copies: the bf16 `Qwen/Qwen2.5-7B@d1497293…` and Instruct `@a09a3545…`, and the 4-bit `mlx-community` copies at `fd815ff0…` and `c26a38f6…`. The 4-bit copies are checked to be byte-identical to Deep's pair digests. Fixtures: the SmolLM2 pair from [smoke_smol.py](engine/tools/smoke_smol.py), plus synthetic Llama models as in engine's tests.
  - Memory caps: 18 GiB on Metal; set explicitly on CUDA.
- **`residual`:** a `ResidualModel` that runs `mlx_lm`'s `model.model.embed_tokens`, `layers` and `norm` in an explicit loop, like [falcon.py](engine/src/vibechecker_engine/backends/falcon.py) lines 93–98. It supports per-layer read and edit hooks, the KV cache and batched decoding with padding masks. It also includes an attention-probability adapter for qwen2 and llama. Engine's Protocols stay untouched.
- **`directions`:**
  - The signature: per layer, the normalized mean difference of each model's residuals over its own generated tokens.
  - Contrastive (CAA) mean differences.
  - Seeded random controls orthogonal to the signature.
  - A3S aggregation, following Tran et al.
  - Each direction is stored as `.npz` with a manifest of model digest, membership hash, precision, n and layer.
- **`interventions`:** projection ablation and scaled addition, at chosen positions and layers.
- **`generate`:** seeded sampling with chat or raw templates, run until at least 300 words, with outputs content-addressed in the research cache.
- **`score`:** adapters for `QuickEngine.analyze`, `DeepEngine.analyze`, `PairExtractor` and the Binoculars and Fast-DetectGPT closed forms, and eval's `RobertaBaseline`. A separate stage reads the cache and writes numeric rows.
- **`baselines`:** the humanizer prompt, and DIPPER under PyTorch on the RTX as an optional extra.
- **`quality`:** a judge harness. The pinned judge model is chosen in the preregistration.
- **`attribution`:** a clause segmenter for English, with Chinese punctuation rules ready; causal clause ablation (KL over the next k tokens); integrated gradients via `mx.grad` on the input embeddings; attention and rollout; and a self-report harness.
- **`study`:**
  - A prefix pool split into development and confirmatory sets by salted hash of the source group.
  - Manifests in canonical JSON with digests.
  - A confirmatory guard: a run refuses to start unless its manifest digest matches a committed preregistration.
  - Runners for signature stability, RQ1 and RQ4.
- **`reports`:** a schema-validated writer for numbers, hex ids and enums only, with a test that rejects free text.
- **`cli`:** `vibechecker-steer models|directions|generate|score|attribute|freeze|report`.

Wiring:

- Add the package to the workspace members and testpaths in [pyproject.toml](pyproject.toml), and refresh `uv.lock`. Its extras pass through to engine's `cpu`, `metal` and `cuda`.
- CI: add `pytest research/steer/tests` to the CPU-MLX step in [phase-zero.yml](.github/workflows/phase-zero.yml).
- Tests:
  - The unhooked loop's logits equal `model(ids)`.
  - Ablating a zero direction changes nothing, and projection removes the component (property-tested with hypothesis).
  - Seeded generation is reproducible.
  - Hardware tests are skipped unless Metal or CUDA is present.

## 5. Chinese-strand tooling (formats and CLI)

- **A research source registry, `research/steer/registry.yaml`:** eval's fields plus `language`, `script`, `register`, research-use and derived-feature rights, provenance dates, memorization risk, and consent and PDPO flags. It has a validator.
- **Contrastive pairs in CSV (UTF-8 with BOM for Excel) or JSONL:** axis, language, register, the positive and negative texts, author and second checker. The validator checks:
  - the fields and declared axes;
  - a second annotator on every pair;
  - the length ratio;
  - script consistency, using OpenCC;
  - fingerprint overlap with evaluation texts.
- **Rating workflow:** export blind packets, with the condition key held separately in the cache; import rating sheets; compute Krippendorff's alpha (ordinal and interval) in numpy, tested against published values.
- **Memorization check:** greedy continuation scored by overlap against the true text. It applies to every prefix source.
- **Documentation:** the formats go in `research/steer/README.md`, written for the researcher.

## 6. Machine windows (ops)

- **A shared core in `ops/windows.py`:** a machine lock (`flock`), a maximum-duration guard with a 4-hour default, signal handling, `try/finally` restore, and a JSONL window log of timestamps, events and exit codes, with no text.
- **The M6 adapter, `ops/m6/research_window.py`:**
  - Factor the `launchctl` helpers out of [install.py](ops/m6/install.py) and [phase1_load.py](ops/m6/phase1_load.py) into `ops/m6/launchd.py`.
  - The window runs in this order: check beat-ad (`system/hk.beatad.px-backup`); boot out `io.vibechecker.inference`; run the job; bootstrap the service again; run `probe.py --wait`; confirm the heartbeat; re-check beat-ad.
  - A guard LaunchAgent restores the service if the controller dies or the deadline passes.
- **Heartbeat confirmation:**
  - `services/inference` records the time of its last accepted heartbeat (numbers only), and `/v1/health` exposes it as `heartbeatAgeSeconds`.
  - Update every exact-match consumer: [probe.py](ops/m6/probe.py), [probe-inference.mjs](ops/probe-inference.mjs) and any web caller.
  - Fix the stale "selects Modal" comment in [app.py](services/inference/src/vibechecker_inference/app.py).
- **The RTX adapter, `ops/rtx/gpu_window.py`:**
  - Runs on Ubuntu 24.04. It pauses only `beat-ad-beta-backup-1` and logs in the event format of [the Phase 1.1 hardware receipt](eval/reports/phase-1/phase-1.1/hardware.json).
  - A transient `systemd-run --on-active` timer is a dead-man switch that unpauses the container. The window verifies the container is running and unpaused on exit.
- **Tests:** `ops/tests` uses fake adapters to cover a job crash, a timeout, a failed restore and a dead controller.
- **Remote use and data sync:** document SSH over the tailnet, and syncing the research cache between the two machines with rsync. Research text never goes to R2 or Supabase.

## 7. Development pilots (development prompts only)

Each run goes through a window on the right machine. Reports go under `research/steer/reports/pilot-*`.

1. Fetch and verify the pinned copies. Confirm the 4-bit copies equal Deep's pair digests.
2. Residual parity: the hooked loop against plain forward passes, and Metal 4-bit against CUDA 4-bit.
3. Signature stability: estimates from 25 and 100 prefixes per layer, on `mlx-metal-q4`, `mlx-cuda-q4` and `mlx-cuda-bf16`, with per-layer cosines across precisions. The reference is Anand et al.'s 0.92 to 0.96.
4. Ablation effect, on about 50 development prompts. Conditions: instruct, ablation at the detector-agnostic layer, the strongest random control and base. Measures: Deep and Quick indexes and bands, the closed forms, the paired-statistics mechanism, and generation throughput.
5. RQ4 attribution latency per signal, which feeds Study 2's latency budget.

## 8. English-first preregistration draft

Write `docs/research/preregistration/study1-en.md` with a frozen manifest from `vibechecker-steer freeze`.

- It covers RQ1 (the primary outcome and its secondary outcomes, apart from AUROC) and RQ4 in English.
- It proposes margins, the judge model and sample sizes from the power analysis, informed by the pilots.
- It defers to later amendments: AUROC, RQ2's human-side evaluation, the ESL check, and RQ3.
- It stays a draft until you approve it for OSF.

## Not in this build

Not built now:

- the writing service and its RFC;
- Study 2;
- confirmatory runs;
- the RQ2 classifier and ESL results, which need fresh human essays;
- RQ3 runs, which need the register and the Chinese corpora;
- MASH, if its code is released;
- a second model family.

Phase 1.2 shares both machines, so its runs should take the same window lock.

## Verification

Run `pnpm verify`, `uv run pytest`, `pnpm --filter @vibechecker/web e2e`, and the research hardware tests on the M6 and the RTX. Re-run the bibliography coverage check after the agenda edits.