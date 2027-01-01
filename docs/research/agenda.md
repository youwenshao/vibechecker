# Research agenda: steering, detection and Chinese literary style

**Drafted 24 November 2026.** This agenda follows the [literature review](steering-landscape.md), and its sources are in [references.bib](references.bib). It stages a computational ML paper and then a CHI user study. It is documentation only. The [architecture boundary](#architecture-boundary) must be agreed before any research code is written.

## Overview

The alignment signature is the residual-stream direction that separates an instruct model from its base model, and it plays three roles. Deep reads its effect through the pair's next-token distributions. Projecting it out during generation is an evasion attack. Reading it as a projection gives a candidate detection feature.

Study 1 tests all three roles on the pair Deep already runs. It adds style directions and a test of focus signals, and it repeats the work in a Chinese literary register. Study 2 puts the steering and the focus signal in front of writers.

```mermaid
flowchart LR
  Pair["Qwen2.5-7B base and instruct pair"] --> Dirs["Directions: alignment signature plus style axes"]
  Dirs --> Steer["Steering: ablate or add during decoding"]
  Dirs --> Probe["Detection: projection features"]
  Steer --> Attack["Study 1: red-team vibechecker and baselines"]
  Probe --> Defend["Study 1: recover detection, check ESL false positives"]
  Dirs --> Focus["Study 1: faithfulness of focus signals"]
  Focus --> UI["Study 2: CHI writing-tool study"]
  Steer --> UI
```

Study 1 answers Gaps 1 to 3 of the review computationally; its only human input is expert rating of texts. Study 2 answers Gap 4 and needs an academic partner for ethics review. [Gaps](steering-landscape.md#10-gaps-and-what-we-can-contribute)

## Study 1: one set of directions for attack, defence and focus

Target: ACL Rolling Review in February 2027, with the EMNLP 2027 cycle as the fallback.

### Models

We use Qwen2.5-7B base and instruct, the pair behind Deep's beta artifact `deep-qwen7b-q4-p512-v4`. Qwen2.5 is strong in both English and Chinese. Research runs on separately pinned copies: one in bf16 and one quantized to 4 bits with the deployment recipe, each verified by digest. The serving artifact and its files are never modified. [Phase 2 verification](../plans/phase-2-evidence.md) · [Models and memory](../rfcs/003-models-and-memory.md) · [Qwen Team, 2024, preprint](https://arxiv.org/abs/2412.15115)

A second model family is optional. Choosing it from the eleven aligned models in Anand et al. keeps the results comparable. [Anand et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.708)

### Directions and interventions

- **Signature.** As in Anand et al., generate base and instruct continuations from the same human-written prefixes. At each layer, take the normalized difference between the two models' mean residual states over their own generated tokens. Estimate it from 25 calibration prefixes and check its cosine against an estimate from 100. [Anand et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.708)
- **Style axes.** For each axis, average the residual differences over contrastive pairs, as contrastive activation addition does. The English axes start from LiteraryBigFive, and the Chinese axes come from the researcher's pairs. Several axes are combined by interference-aware aggregation (A3S), not by averaging. [Rimsky et al., ACL 2024](https://doi.org/10.18653/v1/2024.acl-long.828) · [Zhang et al., Findings EMNLP 2026](https://doi.org/10.18653/2026.findings-emnlp.334) · [Tran et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.2669)
- **Controls.** Five random directions orthogonal to the signature, applied with the same hook and seed, keeping the strongest, as Anand et al. did.

Ablation projects the signature out of the residual stream at every generated token, following the template of single-direction refusal ablation. Steering adds a scaled style direction at a chosen layer. [Arditi et al., NeurIPS 2024](https://openreview.net/forum?id=pH3XAQME6c)

Each layer choice is preregistered in two forms:

- **Detector-agnostic:** the layer where the signature best separates base from instruct generations on the calibration prefixes. No detector is consulted.
- **Adaptive:** the layer that most lowers Deep's index on the calibration prefixes. This is the white-box worst case for our own detector, and it matches Anand et al.'s layer sweep against Pangram. Deep is reported as the selection detector, and every other detector measures transfer.

The best layer chosen on clean inputs can move by up to 17 positions under perturbation, so results are reported for every layer as well as for the chosen ones. [Le & Le, Findings EMNLP 2026](https://doi.org/10.18653/2026.findings-emnlp.1124)

### RQ1: signature ablation as an attack

Does ablating the alignment signature lower the Quick and Deep indexes and the baseline detectors when fluency and meaning are held fixed?

Prompts are essay tasks with human-written opening prefixes. Every output runs to at least 300 words so that Deep admits it, and detectors score the generated continuation alone. [Phase 2 plan](../plans/phase-2.md)

Conditions:

- the instruct model without intervention;
- signature ablation at each preregistered layer;
- the strongest random-direction control;
- the base model;
- a prompt-only humanizer instruction, the kind of prompting that Liang et al. found both reduces bias and bypasses detectors;
- DIPPER paraphrases of the instruct output;
- MASH, if its code and weights are available.

[Liang et al., Patterns 2023](https://doi.org/10.1016/j.patter.2023.100779) · [Krishna et al., NeurIPS 2023](https://openreview.net/forum?id=WbFhFvjjKj) · [Gu et al., Findings ACL 2026](https://doi.org/10.18653/v1/2026.findings-acl.1487)

The detectors are Quick and Deep with their frozen artifacts and band cutoffs (Deep at v4), Binoculars and Fast-DetectGPT through the engine's closed forms, and the eval package's RoBERTa-large baseline. Baseline thresholds are fixed before inference at a 1% false-positive rate on development human text. Third-party detectors are optional; they receive only generated continuations, and only where each corpus licence allows. [Hans et al., ICML 2024](https://proceedings.mlr.press/v235/hans24a.html) · [Bao et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/6b8c6f846c3575e1d1ad496abea28826-Abstract-Conference.html) · [Evaluation harness](../../eval/README.md)

Preregistered non-inferiority margins hold quality fixed against the instruct condition. They cover fluency, relevance to the prompt and, for paraphrases, similarity to the source. A local instruction model from another family judges every condition, and blind human spot checks cover a preregistered sample. A condition outside its margin is reported as trading quality for evasion. Anand et al.'s judge placed ablated text below the instruct model's and well above the base model's. [Anand et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.708)

The primary outcome is Deep's high-band rate on paired outputs, comparing the instruct condition with adaptive ablation. Secondary outcomes are the mean index change, AUROC against fresh human essays and each baseline detector's flag rate.

The mechanism analysis tests whether ablation shrinks the paired-model statistics that Deep reads, and whether a document's projection onto the signature predicts its Binoculars score. [Calibration and uncertainty](../rfcs/004-calibration-and-uncertainty.md) · [Backend interfaces](../../engine/src/vibechecker_engine/backends/base.py)

### RQ2: projection features as a defence

Do projection features onto the same directions recover detection without breaking the repo's subgroup gates?

The features follow SV-Detect: per-layer projections of residual states onto the signature and onto per-layer human-versus-AI directions, pooled per document. They come from the two models Deep already runs, so a product version would add no model. A light classifier is trained on the train partition twice, once on clean data and once with ablated text added. The second version measures the clean-data cost of adversarial training, which averaged 18.7% against MASH. [Vishnyakov & Gaintseva, EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.2161) · [Gu et al., Findings ACL 2026](https://doi.org/10.18653/v1/2026.findings-acl.1487)

Evaluation covers instruct text, ablated text, the paraphrase and humanizer outputs, and fresh human essays by subgroup. Stylistic fingerprints, which survive attacks that defeat standard detectors, are the comparison feature family. [Rivera Soto et al., ICML 2026](https://proceedings.mlr.press/v306/rivera-soto26a.html)

Results are research estimates against the repo's unchanged gates. Pooled ECE must be at most 0.05 and worst-stratum ECE at most 0.08. Human-essay high-band FPR must be at most 2% and essay AUROC at least 0.90. ESL and TOEFL high-band FPR must each be at most 5%, and each native-comparison gap at most 0.03. Every rate carries a Wilson interval. [Phase 1.2](../plans/phase-1.2.md) · [Calibration and uncertainty](../rfcs/004-calibration-and-uncertainty.md)

Before any classifier is trained, compare the signature projections of human ESL and TOEFL essays with those of native essays matched for length. If non-native writing sits toward the instruct side, a projection feature would amplify the bias Liang et al. reported. RQ2 then reports that result and does not tune around it. [Liang et al., Patterns 2023](https://doi.org/10.1016/j.patter.2023.100779)

The deployment quantization gets its own test. Estimate the signature in bf16 and at 4 bits, report the per-layer cosines, and test features trained at one precision on the other. For scale, Anand et al.'s 25- and 100-example directions had cosines of 0.92 to 0.96.

### RQ3: transfer between English and Chinese

Do the directions transfer between English and the Chinese register chosen by the researcher?

The register comes from the [Chinese strand handoff](#chinese-strand-handoff). The product scores only English essays, with minimums of 150 words for Quick and 300 for Deep. Chinese detection therefore uses the zero-shot closed forms on the Qwen pair and a probe trained on Chinese research data. Chinese results describe the method, not the product. [Phase 2 plan](../plans/phase-2.md)

- Estimate the signature and the style directions separately in each language. Compare them layer by layer, and apply each language's directions during generation in the other.
- Report transfer per layer. Language-specific neurons sit mainly in the top and bottom layers, and language steering works best in earlier layers. [Tang et al., ACL 2024](https://doi.org/10.18653/v1/2024.acl-long.309) · [Kang et al., BlackboxNLP 2026](https://doi.org/10.18653/2026.blackboxnlp-1.38)
- Add a 推敲-style critique-and-revise condition, the refinement that lowered probability-based detectors' AUROC on ChangAn. [Li et al., ACL 2026](https://doi.org/10.18653/v1/2026.acl-long.245)
- Blind expert raters compare instruct, base and steered passages for literary quality and for variety. This separates surfacing ability that the instruct model suppresses from merely adding variety. Steering toward creative estrangement is the closest published precedent. [Vechtomova et al., ICCC 2026](https://computationalcreativity.net/iccc26/papers/ICCC26_paper_88.pdf)
- Test every prefix source for verbatim recall before use. The classical canon is the main memorization risk.

### RQ4: faithfulness of focus signals

How well do self-report, attention or gradient attribution, and causal ablation agree with the causal effect on the model's next tokens?

The task is continuation of story and essay text in English and in the chosen register. A preregistered segmenter splits the context into clauses, and each clause gets four scores:

1. **Self-report:** the model lists the phrases its next words depend on, as Spaceship's [focus monitor](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-attention.ts) asks.
2. **Attention:** raw attention and attention rollout.
3. **Gradient:** integrated gradients on the input embeddings, for the log-probability of the next k tokens.
4. **Causal reference:** remove or corrupt the clause and measure the KL divergence of the next k tokens' distributions.

The corruption method and the metric can change which clauses look important. One of each is preregistered, and the alternatives are sensitivity analyses. Agreement with the reference is measured by rank correlation and by precision on the top clauses, plus ERASER comprehensiveness and sufficiency for each signal's top clauses. [Zhang & Nanda, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/06a52a54c8ee03cd86771136bc91eb1f-Abstract-Conference.html) · [Abnar & Zuidema, ACL 2020](https://doi.org/10.18653/v1/2020.acl-main.385) · [Sundararajan et al., ICML 2017](https://proceedings.mlr.press/v70/sundararajan17a.html) · [DeYoung et al., ACL 2020](https://doi.org/10.18653/v1/2020.acl-main.408)

Self-explanations are not faithful by default, so the self-report is tested rather than trusted. [Turpin et al., NeurIPS 2023](https://openreview.net/forum?id=bzs4uPLXvi) · [Madsen et al., Findings ACL 2024](https://doi.org/10.18653/v1/2024.findings-acl.19)

Study 2's measured focus monitor uses the most faithful signal that fits the interface's latency budget, which the Study 2 preregistration fixes. If the causal reference itself is fast enough, it becomes the monitor.

### Data, preregistration and statistics

- **Freeze before inference:** memberships by hash, seeds, model revisions and weight digests, prompts, layer rules, margins, thresholds and the analysis plan. Publish them with an OSF preregistration and commit the digests, as Phase 1.2 does.
- **Reserved data:** read only the train and calibration partitions and new sources registered for the study. Never read the final test fold, the prospective audit reservation or the withheld specificity controls. Exclude their source groups and known human source aliases with the existing eval code.
- **Fresh human text:** Deep was fitted and calibrated on those partitions, so reported human-side rates come from new licensed sources outside the registry. They include native, ESL and TOEFL essays in English, and human writing in the chosen Chinese register.
- **Raw text:** generated and human texts stay in the pinned research cache. Logs, receipts and reports hold only numbers, identifiers and hashes.
- **Size:** set by a power analysis in the preregistration, with at least 125 held-out prompts per language and condition, the size Anand et al. used for the random control.
- **Statistics:** McNemar's exact test for paired flags, Wilson 95% intervals for rates, a paired bootstrap grouped by source for index and AUROC differences, and Holm correction across each study's primary family. Null and negative results are reported.

[Phase 1.2](../plans/phase-1.2.md) · [Evaluation harness](../../eval/README.md)

## Study 2: knobs backed by activations or by prompts

Target: CHI 2028, submitted in September 2027. Study 2 needs ethics approval through an academic partner and an OSF preregistration.

Each participant writes under three conditions:

- **Prompt-backed knobs with a self-reported focus monitor**, a faithful Spaceship baseline running on our model;
- **Activation-backed knobs with the measured focus monitor** chosen in RQ4;
- **No AI.**

The two AI conditions share the interface and the model. Only the mechanism behind the knobs and the monitor differs. Neither participants nor session staff are told which mechanism a session uses, though the no-AI condition cannot be blinded.

Participants are bilingual writers recruited through the partner. The three conditions have six orders, and 48 participants, eight per order, is a planning number until the preregistered power analysis. Forty-eight paired observations give 80% power for an effect of d_z = 0.41 at a two-sided α = 0.05, or 0.48 after Bonferroni correction across three primary comparisons. Language is a blocking factor. Within each order, half the participants write in English and half in the chosen Chinese register, the same register as RQ3.

The tool is human-led and reflective. The writer drafts, and the tool offers knobs, the focus monitor and short alternative continuations to scrub between. It does not draft whole passages. Reflective, human-led modes preserved diversity and ownership where a model-led mode eroded them, and NarrativeLoom's variation-and-selection loop is the model for scrubbing. [Maier et al., CHI 2026](https://doi.org/10.1145/3772318.3791185) · [Ma et al., CHI 2026](https://doi.org/10.1145/3772318.3790416)

Measures:

- **Ownership:** perceived ownership and authorship declaration, after Draxler et al.
- **Diversity across participants:** similarity among texts written to the same prompt within each condition, as in Padmakumar & He and Doshi & Hauser.
- **Reactive writing:** from interaction logs, the time spent reading and judging suggestions against the time spent composing, and the share of the final text that began as a suggestion, following Bhat et al.
- **Perceived and actual control:** after each knob change, the writer rates how far the text followed it. Actual control comes from comparing each steered generation with an unsteered one on the same random draws, and from an independent judge's realization rating. Interface metaphors shape perceived agency, so the labels are identical across conditions.
- **Quality:** blind expert ratings, with Chinese texts rated under the strand's rater protocol.

[Draxler et al., TOCHI 2024](https://doi.org/10.1145/3637875) · [Padmakumar & He, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/02dec8877fb7c6aa9a79f81661baca7c-Abstract-Conference.html) · [Doshi & Hauser, Science Advances 2024](https://doi.org/10.1126/sciadv.adn5290) · [Bhat et al., CHI 2026](https://doi.org/10.1145/3772318.3791529) · [Carrera et al., CHI 2026](https://doi.org/10.1145/3772318.3791952)

The three preregistered primary comparisons, with Holm correction, are:

- ownership between the two AI conditions;
- the gap between perceived and actual control between the two AI conditions;
- diversity in each AI condition against the no-AI control.

Drafts and logs follow the partner's approved protocol. They never enter VibeChecker's production systems, Supabase or detector training.

## Chinese strand handoff

This is a one-page checklist for the Chinese Literature researcher. Decide by the end of December 2026 so that the choices enter the Study 1 preregistration.

**1. Register.** Choose one register for RQ3 and for Study 2's Chinese block.

| Register | Detection evidence | Study 2 writers | Notes |
| --- | --- | --- | --- |
| 現代散文 | C-HAT-Bench literature domain | Most bilingual writers | Closest to Hong Kong student writing |
| 小說 | C-HAT-Bench literature domain | Most bilingual writers | Long samples |
| 文言 | None in our review | Specialists | Memorized canon; little modern human writing |
| 詩詞 | ChangAn | Specialists | Memorized canon; 平仄 and rhyme give checkable criteria |

**2. Script and variety.** Traditional characters match the zh-HK audience, while ChangAn's online sources are mainland platforms. Keep one script per study and record any conversion, because conversion changes tokenization.

**3. Corpus and licensing.** For each candidate, check research-use rights, whether derived features may be published, documented human provenance with dates, and memorization risk.

- **ChangAn:** classical poems by 282 modern authors, collected from Xiaohongshu, Baidu Tieba and published anthologies. Check the release licence and the authors' terms.
- **C-HAT-Bench:** 1,000 literature passages from 102 modern works, released with a preprint. Check the passages' copyright status.
- **Licensed modern prose:** out-of-copyright works are easiest to clear but most likely memorized. Recent works need permission.
- **Hong Kong student writing:** matches the zh-HK audience. It needs consent, compliance with the Personal Data (Privacy) Ordinance and the partner's ethics review.

[Li et al., ACL 2026](https://doi.org/10.18653/v1/2026.acl-long.245) · [Yang et al., 2026, preprint](https://arxiv.org/abs/2609.32770)

**4. Contrastive pairs.**

- Pick three to five axes. Start from LiteraryBigFive's English axes and decide which have Chinese counterparts, such as Classicism and 文白 or Emotionality and 抒情. Then add axes native to the register, such as 含蓄 against 直白, or the density of 用典.
- Each pair holds the content fixed and changes one axis. A second annotator checks every pair.
- Plan for 100 pairs per axis and language: estimate from 25 to 100 of them and validate on the rest. Twenty-five sufficed for the signature, but style axes may need more.
- Decide whether English and Chinese pairs are translations of each other or independent pairs written to one definition. Translations test transfer directly but risk translationese.
- Pairs never come from evaluation texts, and they stay in the research cache.

[Zhang et al., Findings EMNLP 2026](https://doi.org/10.18653/2026.findings-emnlp.334) · [Anand et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.708)

**5. Rater protocol.**

- At least three raters expert in the register, blind to condition and model.
- A rubric with anchored examples for literary quality, register fidelity and originality, piloted on texts outside the study.
- Krippendorff's α for each dimension, with the minimum fixed in the preregistration.
- Payment, consent and whether the partner treats rating as human-participant research, all settled before recruitment.

## Compute

**M6** (Mac mini, 32 GB, shared with macOS and beat-ad). It runs MLX on Metal at the deployment's 4-bit precision, for the 4-bit direction estimates and for Metal scoring with the frozen Quick and Deep artifacts. The research backend runs Qwen2's decoder layers in an explicit loop, as the engine's Falcon model does, so that it can read and edit the residual stream between blocks. [Falcon backend](../../engine/src/vibechecker_engine/backends/falcon.py)

The serving stack already uses most of VibeChecker's 18 GB memory cap, and vibechecker.io has no fallback inference URL. Research therefore runs in logged windows with the inference service stopped, and the research process stays under the same cap. Leave beat-ad running and check its health before and after each window. Then restart the service and confirm that the heartbeat is fresh. The site reports both engines busy during a window. [Master plan, memory per hardware tier](../../.cursor/plans/vibechecker_master_plan_d777291b.plan.md) · [Phase 2 verification](../plans/phase-2-evidence.md)

**RTX 5090 workstation** (32 GB, on the tailnet). It runs the same MLX residual-stream seam on CUDA (`mlx-cuda-bf16` and `mlx-cuda-q4`), keeping one intervention implementation across both hosts and matching engine scoring numerics. PyTorch hook libraries (pyvene and NNsight) were considered and set aside so precision comparisons do not mix runtimes; PyTorch is used only for external baselines without MLX ports (such as DIPPER) and the existing ModernBERT encoder. The bf16 pair takes about 29 GB, so one model is resident at a time; direction estimation and ablated generation each need only one. The workstation also runs DIPPER, the local judge and the engine's CUDA path for scoring and parity checks. During GPU work, pause only `beat-ad-beta-backup-1`, log pause and restore times, restore on exit or failure, and verify that it is running and unpaused. [Wu et al., NAACL 2024 demos](https://doi.org/10.18653/v1/2024.naacl-demo.16) · [Fiotto-Kaufman et al., ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/hash/e6c65eb9b56719c1aa45ff73874de317-Abstract-Conference.html) · [Phase 1.2](../plans/phase-1.2.md)

**Modal** is backup only. The Modal hold from Phase 1.2 stays in place, and any Modal run would use the same pinned copies and digests.

Every result records its backend (`mlx-metal-q4`, `mlx-cuda-q4` or `mlx-cuda-bf16`), model revisions and digests, code revision, seeds and run time. Results from different backends are reported separately, never pooled. Logs hold no text.

## Dual-use policy

- Never ship signature ablation as a feature users can turn on. The writing service loads only style directions, and its RFC must state how it excludes the signature.
- Publish the red-team findings together with the defence.
- A detector signal from RQ2 enters the product only as a new engine version, fitted and gated by eval's existing release process. The held-out report determines release eligibility.
- Before the preprint appears, tell the maintainers of any third-party detector we evaluated.

[Repository rules](../../AGENTS.md) · [Phase 1.2](../plans/phase-1.2.md)

## Architecture boundary

The research workspace boundary is specified in [RFC-011](../rfcs/011-research-workspace.md).

- **Research package (`research/steer`, module `vibechecker_steer`):** a separate `uv` workspace member with an explicit MLX residual-stream seam, direction extraction, decoding interventions, RQ4 attribution, study runners and a schema-guarded numeric report writer. It imports `vibechecker_engine` for scoring and `vibechecker_eval.research_access` for corpus access; nothing in the product packages imports it, and `LMBackend` / `PairBackend` stay unchanged. Any RQ2 detection feature graduates into `engine` behind a new artifact version and `eval`'s release gates. [Backend interfaces](../../engine/src/vibechecker_engine/backends/base.py) · [Workspace](../../pyproject.toml) · [Models and memory](../rfcs/003-models-and-memory.md)
- **Writing service:** deferred until after Study 1 settles the steering mechanism and focus signal. It will build on AutoCUSIS's multi-product monorepo restructure (RFC-007), run generation as its own service so the Next.js detector app keeps talking only to `services/inference` and Supabase, and add a drafts privacy addendum to [RFC-006](../rfcs/006-privacy-and-retention.md). [Repository rules](../../AGENTS.md) · [AutoCUSIS plan](../../.cursor/plans/autocusis_architecture_plan_5e9c4b87.plan.md)
- **RFC numbering:** consolidated in [docs/rfcs/README.md](../rfcs/README.md). The writing-service RFC takes the next free number when drafted.
- **Out of scope:** the CUHK course scheduler, AutoCUSIS, has its own plan.

## Timeline

| When | Milestone |
| --- | --- |
| Dec 2026 | Infrastructure, development pilots and English-first Study 1 preregistration (RQ1 primary/generated-text outcomes and RQ4); the researcher picks the Chinese register and fresh human essay sources |
| Jan 2027 | English confirmatory runs; Chinese amendment and fresh-human amendment (RQ1 AUROC, RQ2 human-side and ESL checks, RQ3) once corpora are cleared |
| Feb 2027 | ACL Rolling Review submission, with EMNLP 2027 as the fallback |
| Spring 2027 | Ethics approval through a partner, then the writing-service RFC and the prototype |
| Summer 2027 | Study 2 |
| Sept 2027 | CHI 2028 submission |

One month for four research questions is tight. The EMNLP 2027 fallback absorbs a slip.

[Literature review](steering-landscape.md) · [Bibliography](references.bib)
