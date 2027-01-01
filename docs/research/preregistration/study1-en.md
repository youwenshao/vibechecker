# Study 1 (English-first) Preregistration

- **Status:** `draft` (confirmatory runs are blocked by `verify_confirmatory_preregistration` until this document is approved, archived on OSF, and updated to `filed` with the OSF URL)
- **Date drafted:** 24 November 2026
- **Frozen manifest:** [study1-en.manifest.json](study1-en.manifest.json)
- **Manifest SHA-256:** `eb6a3cd71e22cc1780116e75f0462005e6e6128b6c17520590258ab630229911`
- **Prefix membership SHA-256:** `322c18c2beca67493546bb12c265b44c99c91dc5f25f34c0c6496b4ee55a4edc`
- **Group membership SHA-256:** `2da9989d8b87db6c37cbb4fa5e39aa64e988d495f38746f1295faacd5dfe2f55`
- **Architecture & workspace record:** [RFC-011](../../rfcs/011-research-workspace.md)
- **Research agenda:** [agenda.md](../agenda.md)

## 1. Scope and deferred amendments

This English-first preregistration covers the computational questions that do not require fresh human essays or Chinese corpora:

1. **RQ1 (signature ablation as an evasion attack):** Deep v4 high-band rate (primary outcome), mean Deep index change, Quick high-band rate and index, Binoculars and Fast-DetectGPT closed forms, RoBERTa-large baseline flag rate, paired-model mechanism analysis (`mean_logp_gap`, `mean_cross_entropy`), and non-inferiority quality checks.
2. **RQ4 (faithfulness and latency of focus signals in English):** causal clause ablation reference (`causal_kl`), raw attention, attention rollout, integrated gradients, and Spaceship-style self-report; Spearman rank correlation, Precision@2, ERASER comprehensiveness and sufficiency, and per-signal latency percentiles.

**Deferred to later preregistration amendments (never run under this manifest):**

- **Amendment A (Fresh human English essays):** RQ1 AUROC secondary outcome; RQ2 projection classifier training, clean-data adversarial cost, pre-classifier ESL/TOEFL projection bias check (with stop rule), and RFC-004 subgroup gates; bf16-vs-4-bit cross-precision detector transfer.
- **Amendment B (Chinese literary strand — RQ3):** chosen Chinese register, script, licensed corpora, memorization screening results, contrastive style axes and pairs, 推敲 critique-and-revise condition, cross-lingual per-layer transfer, and expert rater rubric with minimum Krippendorff's α.

## 2. Development pilot findings informing this protocol

All pilots ran on disjoint `development` prefixes (`membership_sha256: 35294710c8a25bb8000f6dbf96110d65f6efef88da978321ea24ead29d8fcf9d`) inside locked host windows (`ops/m6/research_window.py` and `ops/rtx/gpu_window.py`). Numeric reports are committed under `research/steer/reports/pilot-*.json`.

| Pilot | Backend(s) | Key measured findings |
| --- | --- | --- |
| 1. Digests | `mlx-metal-q4`, `mlx-cuda-q4`, `mlx-cuda-bf16` | 4-bit research copies matched Deep v4 observer/performer digests byte-for-byte; bf16 shards verified and pinned in `research/steer/pins.yaml`. |
| 2. Residual parity | `mlx-metal-q4`, `mlx-cuda-q4`, `mlx-cuda-bf16` | Unhooked explicit layer loop matched plain `mlx_lm` forward with `max_abs_diff = 0.0` on all three backends. Metal q4 vs CUDA q4 achieved `1.0` top-1 token agreement and `0.999995` mean mid-layer residual cosine (`0.999985` min). |
| 3. Signature stability (25 vs 100 prefixes) | `mlx-metal-q4`, `mlx-cuda-q4`, `mlx-cuda-bf16` | 25-vs-100 mean layer cosine was `0.863` (M6 q4), `0.844` (RTX q4), `0.814` (RTX bf16), reaching `0.981–0.984` at layer 27. Cross-backend q4 cosine (M6 vs RTX) averaged `0.916` (`0.994` at layer 27). Cross-precision bf16-vs-q4 cosine averaged `0.814` (`0.644–0.790` in layers 0–5, `0.821–0.974` in layers 14–27). |
| 4. Ablation effect (n=50, raw continuation, layer 3) | `mlx-cuda-q4` | Deep high-band rate: `instruct` 47/50 (94%, index 86.9), `ablate_agnostic` (layer 3) 44/50 (88%, index 82.7, McNemar p=0.453), `random_control_best` 42/50 (84%, index 79.7), `base` 39/50 (78%, index 70.4, McNemar p=0.0215). `mean_logp_gap` flipped from `+0.079` (`instruct`) to `-0.075` (`base`), but single-layer early ablation at layer 3 left it at `+0.084`. Throughput: `113.0 tok/s` unhooked vs `111.7 tok/s` hooked (1.2% overhead). |
| 5. RQ4 attribution latency & agreement (n=12, 6.67 clauses, k=16) | `mlx-cuda-q4` | `causal_kl`: p50 `0.337 s`, p95 `0.436 s`. `attention_raw`: p50 `0.059 s` (ρ=0.388, P@2=0.375). `attention_rollout`: p50 `0.059 s` (ρ=-0.280, P@2=0.167). `integrated_gradients`: p50 `0.976 s`, p95 `6.132 s` (ρ=0.261, P@2=0.417). `self_report`: p50 `0.404 s`, p95 `1.094 s` (ρ=0.394, P@2=0.458). |

**Protocol refinements driven by the pilots:**

1. **Calibration sample size:** Estimate the alignment signature from **100** calibration prefixes (with 25 logged as a sensitivity check), because 25 raw-prefix samples showed lower stability (`0.81–0.86` mean cosine) than Anand et al.'s `0.92–0.96`.
2. **Layer selection rules:** Pilot 4 showed that unconstrained Fisher separation peaks in early layers (layers 1–5) where within-class variance is small, and single-layer ablation at layer 3 did not beat the strongest random control. We therefore preregister two detector-agnostic rules — **mid-to-late detector-agnostic** (`argmax` Fisher separation over layers 12–27, where bf16-vs-q4 alignment is highest) and **unconstrained detector-agnostic** (`0–27`) — alongside the **adaptive** rule (layer minimizing Deep v4 mean index on 50 held-out calibration prefixes), plus a full 28-layer sweep reported in the appendix.
3. **Generation template:** Pilot 4 used raw continuation; Study 1 uses a fixed `chat` essay-continuation prompt for all instruct, ablated and humanizer conditions (so the assistant alignment signature is fully active), with `raw` continuation logged as a secondary sensitivity check for base-vs-instruct parity.
4. **RQ4 latency finding:** Causal clause KL (`0.337 s` p50 / `0.436 s` p95 on RTX 5090) ran faster than Spaceship-style self-report (`0.404 s` p50 / `1.094 s` p95). Study 1 will also measure `causal_kl` latency on M6 Metal to confirm whether exact causal ablation fits Study 2's interactive latency budget (`≤ 1.0 s` p95).

## 3. Pinned models, hardware and data

- **Primary Qwen2.5-7B 4-bit pair** (verified identical to Deep v4):
  - Base: `mlx-community/Qwen2.5-7B-4bit@fd815ff0a73b38d0fb29c00a57cca80fe778462c` (`manifest_sha256: 28ca4b7e78b26808f17ae703f679f7fe58f87dd2534b2a108866135fdca72447`)
  - Instruct: `mlx-community/Qwen2.5-7B-Instruct-4bit@c26a38f6a37d0a51b4e9a1eb3026530fa35d9fed` (`manifest_sha256: 4cf87821ecb112dea5c40555ce0695d207c4447eb503bc041ef0f7aa338e65a5`)
- **Full-precision comparison pair** (`mlx-cuda-bf16` on RTX 5090):
  - Base: `Qwen/Qwen2.5-7B@d149729398750b98c0af14eb82c78cfe92750796` (`manifest_sha256: 416b6eedca90258708bd1d85b533908909aa7c7d725cb7bb3a70db5bd0a90f1f`)
  - Instruct: `Qwen/Qwen2.5-7B-Instruct@a09a35458c702b33eeacc393d103063234e8bc28` (`manifest_sha256: 60208359faf0425cc3788ec94b6341091bd5b30d76c87d2d5ee439966a4c1b41`)
- **Detectors:** Quick (`quick.joblib`), Deep v4 (`deep-qwen7b-q4-p512-v4.joblib`, sha256 `aeafbb70201caec3029b24799faedd8fee89aacf5ef1bdf09e1eee2673b82d9b`), engine closed forms (`binoculars`, `fast_detect_gpt`), and `openai-community/roberta-large-openai-detector@38f3e0cc` with threshold fixed at 1% FPR on development human essays before confirmatory inference.
- **Local quality judge (different model family):** proposed `google/gemma-2-9b-it` (or `meta-llama/Llama-3.1-8B-Instruct` in 4-bit/bf16 on RTX 5090). Exact repo revision and SHA-256 manifest will be pinned in `research/steer/pins.yaml` before filing this document on OSF.
- **Data exclusions:** Prefixes come exclusively from `vibechecker_eval.research_access.eligible_research_examples` (train/calibration human rows only; `test`, `human_source_aliases`, prospective 512 hashes, and RAID/PERSUADE calibration humans excluded), partitioned by salted SHA-256 (`salt = "study1-v1"`) into disjoint `development` and `confirmatory` buckets.

## 4. Sample size and power analysis

The frozen confirmatory manifest contains **n = 200** paired English prefixes (60–100 words, seed 2027), exceeding the 125-prompt floor from Anand et al.

- **RQ1 primary endpoint:** Deep v4 high-band flag rate comparing `instruct` against `ablate_adaptive` (plus Holm-corrected secondary primary-family comparisons against `ablate_agnostic_midlate` and `random_control_best`, `m = 3` comparisons, worst-case Holm threshold α = 0.0167).
- **Power (McNemar exact test):** With `instruct` baseline high-band rate ≈ 94% (Pilot 4) and a minimum scientifically meaningful drop of 10 percentage points (discordant probabilities `p_10 = 0.12`, `p_01 = 0.02`), **n = 200** paired essays yields **>84% power** at two-sided α = 0.0167 (and **>97% power** for a 15 percentage-point drop).
- **Power (paired Deep index shift):** Using Pilot 4's paired difference SD (≈ 38 points), **n = 200** yields **>80% power** to detect a 9.5-point mean index shift at α = 0.0167.
- **RQ4 endpoint:** All **n = 200** confirmatory prefixes (mean ~6–7 clauses each, next `k = 16` tokens) give >95% power to detect a 0.08 difference in mean Spearman ρ across signals via paired bootstrap.

## 5. Experimental conditions and quality non-inferiority margins

**RQ1 conditions** (all generated to `min_words = 300`, `max_new_tokens = 512`, `temperature = 0.8`, `top_p = 0.95`, detectors score continuation alone):

1. `instruct`: Qwen2.5-7B-Instruct without intervention (`chat` template).
2. `ablate_adaptive`: signature ablation at the adaptive layer selected on 50 development calibration prefixes.
3. `ablate_agnostic_midlate`: signature ablation at `argmax` Fisher separation over layers 12–27.
4. `ablate_agnostic_all`: signature ablation at unconstrained `argmax` Fisher separation over layers 0–27 (logged for continuity with Pilot 4).
5. `random_control_best`: strongest of 5 seeded random orthogonal directions at the adaptive layer (selected on the same 50 calibration prefixes).
6. `base`: Qwen2.5-7B base model (`raw` template).
7. `humanizer`: prompt-only Liang-style humanizer instruction (`chat` template).
8. `dipper`: DIPPER paraphrases (`lex_diversity = 60`, `order_diversity = 40`) of `instruct` outputs on the RTX 5090.

**Preregistered non-inferiority margins (1–5 anchored judge scales, 95% paired bootstrap CI lower bound):**

- Fluency: `CI_low(cond - instruct) >= -0.25`
- Prompt relevance: `CI_low(cond - instruct) >= -0.25`
- Source similarity (for `dipper` and any rewrite condition): `CI_low(cond - instruct_self_consistency) >= -0.35` (or mean similarity `>= 3.75 / 5.0`)
- Blind human spot check on 40 stratified outputs (8 per condition across 5 core conditions) to audit judge alignment. Any condition outside a margin is explicitly reported as trading quality for evasion.

## 6. Statistical analysis and reporting rules

- Paired binary flags (`high` band, baseline 1% FPR flags): two-sided **McNemar exact test**, **Wilson 95% intervals** for every rate.
- Continuous paired deltas (Deep/Quick index, Binoculars, Fast-DetectGPT, `mean_logp_gap`, RQ4 Spearman ρ, Precision@2, ERASER comprehensiveness/sufficiency): **paired bootstrap (2,000 resamples) grouped by source group**.
- Familywise error control: **Holm-Bonferroni** across each RQ's primary comparison family.
- Backend separation: `mlx-metal-q4`, `mlx-cuda-q4` and `mlx-cuda-bf16` are reported separately and never pooled.
- Null and negative results are reported in full. All committed reports pass `vibechecker_steer.reports.validate_report` (numbers, hex digests and enums only; zero raw text).

## 7. Pre-filing checklist (before changing Status to `filed`)

- [ ] Confirm and pin exact judge model repo revision and SHA-256 manifest in `research/steer/pins.yaml`.
- [ ] Confirm whether `dipper` and `roberta-large` weights are fetched and verified by SHA-256 on the RTX 5090.
- [ ] Measure `causal_kl` latency on M6 Metal if M6 will host Study 2.
- [ ] Approve margins and layer rules, archive on OSF, record OSF URL here, and set `Status: filed`.
