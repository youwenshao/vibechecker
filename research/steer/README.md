# Steering research workspace (`vibechecker-steer`)

This package implements the computational experiments and researcher tooling defined in [RFC-011](../../docs/rfcs/011-research-workspace.md) and the [research agenda](../../docs/research/agenda.md).

Raw texts (human prefixes, contrastive pairs, generated continuations and rating passages) live only in the git-ignored local cache (`research/steer/.cache`). Reports, manifests and logs hold only numbers, identifiers and SHA-256 digests.

## Guide for the Chinese Literature researcher

You can work in Excel/Numbers (UTF-8 CSV with BOM) or JSONL. The CLI validates every file before any model runs.

### 1. Registering a corpus (`research/steer/registry.yaml`)

Add each candidate corpus to `sources:` with these required fields:

- `id`, `source`, `version`, `license`, `commercial_ok`, `share_alike`
- `use`: `calibration` | `evaluation` | `contrastive` | `excluded`
- `language`: e.g. `zh-HK`, `zh`, `en`
- `script`: `Hant` (Traditional) | `Hans` (Simplified) | `Latin` | `mixed`
- `register`: `modern_prose` | `fiction` | `classical_prose` | `classical_poetry` | `academic_essay` | `other`
- `research_use_rights`: summary of license / permission terms
- `derived_features_publishable`: `true` or `false`
- `provenance_dates`: composition / publication date range
- `memorization_risk`: `low` | `medium` | `high`
- `consent_status`: `not_applicable` | `pending` | `obtained` (sources with `pending` consent must use `use: excluded`)
- `pdpo_compliant`: `true` or `false` (must be `true` unless `use: excluded`)

Validate:

```sh
uv run vibechecker-steer registry
```

### 2. Authoring contrastive pairs (CSV or JSONL)

Each row holds the content fixed and changes one stylistic axis. Save spreadsheets as **CSV UTF-8 (with BOM)** or JSONL with these columns:

| Column | Requirement |
| --- | --- |
| `pair_id` | Unique ID, e.g. `zh-hanxu-001` |
| `axis` | Style axis name, e.g. `hanxu_vs_zhibai`, `wenbai`, `shuqing`, `yongdian` |
| `language` | `zh-HK`, `zh`, `en` |
| `register` | Chosen register from the checklist |
| `script` | `Hant`, `Hans`, or `Latin` (kept consistent within a study) |
| `positive_text` | Passage exhibiting the positive pole of the axis |
| `negative_text` | Matched passage with the same content at the opposite pole |
| `author` | Annotator ID who drafted the pair |
| `checker` | Second annotator ID (must differ from `author`) |

Validate format, second annotator, length balance, OpenCC script consistency and zero overlap with evaluation texts:

```sh
uv run vibechecker-steer pairs path/to/pairs.csv --axes wenbai,shuqing,hanxu_vs_zhibai
```

### 3. Blind expert rating packets and Krippendorff's alpha

Passages are exported to blind CSV (UTF-8 BOM, opens directly in Excel) and JSONL sheets with randomized `item_id`s. The mapping back to model/condition stays inside `research/steer/.cache/blind_keys/` and is never sent to raters.

Each rater fills in `rater_id` and integer scores (1–5) for `literary_quality`, `register_fidelity` and `originality`. Compute inter-rater reliability across all rater sheets:

```sh
uv run vibechecker-steer ratings rater1.csv rater2.csv rater3.csv --level ordinal
```

### 4. Memorization screening

Before any prefix source (especially classical texts or out-of-copyright prose) enters Study 1, run greedy continuation screening (`vibechecker_steer.memorization.check_prefix_memorization`) to flag passages that the base model recalls verbatim.

## Remote execution and cache sync over the tailnet

Research runs execute inside host window wrappers so production and co-resident jobs stay safe:

- **M6 (Metal 4-bit):** `python ops/m6/research_window.py -- uv run ...`
- **RTX 5090 (CUDA 4-bit / bf16):** `python ops/rtx/gpu_window.py -- uv run ...`

Sync the local research cache directly between the M6 and the RTX workstation over the Tailscale tailnet with `rsync`. Never upload raw research texts to Cloudflare R2 or Supabase:

```sh
rsync -avz --progress research/steer/.cache/blobs/ <peer-host>:~/vibechecker/research/steer/.cache/blobs/
rsync -avz --progress research/steer/.cache/directions/ <peer-host>:~/vibechecker/research/steer/.cache/directions/
```
