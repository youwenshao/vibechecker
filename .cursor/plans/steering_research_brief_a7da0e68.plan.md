---
name: Steering research brief
overview: Write a cited literature review and gap analysis on LLM steering (including an assessment of Spaceship), and a staged research agenda. The agenda covers an ML paper on one set of activation directions used for both writing control and AI-text detection in English and Chinese, then a CHI user study. Research code will be kept separate from the frozen detector.
todos:
  - id: bib
    content: Verify every citation (venue, DOI or URL, peer-review status) and write docs/research/references.bib
    status: completed
  - id: landscape
    content: "Write docs/research/steering-landscape.md: the claim-by-claim review, the Spaceship assessment and the gap analysis"
    status: completed
  - id: agenda
    content: "Write docs/research/agenda.md: Study 1 and Study 2 designs, preregistration rules, compute, dual-use policy, timeline"
    status: completed
  - id: zh-handoff
    content: Add the Chinese-register decision checklist and corpus candidates for the Chinese Literature researcher to the agenda
    status: completed
  - id: boundary
    content: "Record the architecture boundary in the agenda: separate research package; a future writing-service RFC numbered after AutoCUSIS's RFC 007 and 008, built on the multi-product monorepo; scheduler out of scope"
    status: completed
isProject: false
---

# Steering research brief and agenda

## Decisions from scoping

- Deliverable: a cited literature review and gap analysis, plus a research agenda with experiment designs. Documentation only; no runtime code in this plan.
- Focus: one study linking steering and detection through shared activation directions, plus a Chinese literary strand.
- Outcome: a peer-reviewed paper backed by a shipped feature.
- Timeline, staged: an ML paper first (ACL Rolling Review around Feb 2027, or EMNLP 2027), then an HCI paper (CHI 2028).
- Chinese register: chosen by the Chinese Literature researcher after reading the brief.
- Ethics: a human-participant study needs an academic partner, so the first paper stays computational.
- Compute: the M6 (not yet serving real clients), the RTX 5090 workstation on the tailnet (pausing processes for windows and restoring them), and Modal as backup.
- The CUHK course scheduler (AutoCUSIS) has its own plan: [autocusis_architecture_plan_5e9c4b87.plan.md](autocusis_architecture_plan_5e9c4b87.plan.md).

## Deliverables

- [docs/research/steering-landscape.md](docs/research/steering-landscape.md): the literature review, the Spaceship assessment and the gap analysis.
- [docs/research/references.bib](docs/research/references.bib): every citation with its venue and DOI or URL. Preprints and blog-only work are tagged `note = {not peer-reviewed}`.
- [docs/research/agenda.md](docs/research/agenda.md): the staged studies, preregistration rules, compute, the dual-use policy, the architecture boundary and the timeline.

All three are in English, with Chinese terms in their original script where needed. They follow the house style of `docs/rfcs`: short declarative paragraphs and evidence links.

## 1. Literature review (`steering-landscape.md`)

Organise it by claim. Under each claim, list the supporting and the contrary evidence:

- **Behaviour sits in a low-dimensional slice of the model.**
  - Intrinsic dimensionality (Aghajanyan, ACL 2021)
  - LoRA (ICLR 2022)
  - Lottery ticket hypothesis (ICLR 2019)
  - Task arithmetic (ICLR 2023)
  - Safety concentrated in about 3% of weights (Wei et al., ICML 2024)
  - Language-specific neurons (Tang, ACL 2024)
  - Knowledge neurons and ROME/MEMIT (ACL 2022, NeurIPS 2022, ICLR 2023)
- **Post-training selects latent behaviour.**
  - In favour: LIMA (NeurIPS 2023), URIAL (ICLR 2024), Lake et al. (NAACL 2025), Prakash et al. (ICLR 2024), Jain et al. (ICLR 2024).
  - Against: "Revisiting the Superficial Alignment Hypothesis"; Venhoff et al. (PMLR 2026: RL recovers about 76% of the gap from base to reasoning model, supervised distillation about 11%); Elicitation Game (ICML 2025).
- **Activation steering works for traits and style.**
  - ActAdd; contrastive activation addition (ACL 2024); inference-time intervention (NeurIPS 2023); representation engineering; ReFT (NeurIPS 2024); persona vectors (preprint)
  - A3S authorship style (EMNLP 2026); creative-estrangement steering (ICCC 2026); LiteraryBigFive (preprint)
- **Limits of steering.**
  - AxBench (ICML 2025): prompting 0.894 against sparse-autoencoder steering 0.165
  - Steering reliability (Tan et al., NeurIPS 2024); adversarial brittleness (EMNLP Findings 2026)
  - Interference when composing directions (EMNLP Findings 2026; BlackboxNLP 2026)
- **Attention and self-explanation are not faithful explanations.** Jain and Wallace (NAACL 2019), Wiegreffe and Pinter (EMNLP 2019), Turpin et al. (NeurIPS 2023). PASTA attention steering (Zhang, ICLR 2024) is the genuine "attention lock".
- **Detection and evasion.**
  - Detectors: Binoculars (ICML 2024), Fast-DetectGPT (ICLR 2024)
  - Bias against non-native writers: Liang et al. (Patterns 2023)
  - Evasion: DIPPER (NeurIPS 2023); PASTA alignment-signature ablation (EMNLP 2026); MASH (ACL Findings 2026). Evasive text still carries a stylistic fingerprint (2025)
  - SV-Detect (EMNLP 2026); ChangAn (ACL 2026); C-HAT-Bench (2026)
- **Co-writing studies (HCI).**
  - CoAuthor (CHI 2022); opinionated language models (CHI 2023)
  - Diversity loss: Padmakumar and He (ICLR 2024); Doshi and Hauser (Science Advances 2024); Kirk et al. (ICLR 2024)
  - CHI 2026: model-led versus human-led co-creation (N = 486 and 640), Reactive Writers, interface metaphors and ownership

Flag the name collision between the two papers called PASTA.

## 2. Spaceship assessment

Map each claimed feature to what the code does and to the real technique it gestures at:

- **Focus monitor**: a prompted self-report in `src/text/live-attention.ts`. The real equivalents are attribution and causal ablation.
- **Attention lock**: key phrases inserted into the prompt in `src/text/live-completion.ts`. The real equivalent is PASTA attention steering.
- **Future vector steering**: a fixed list of nine dimensions with strength words, in `src/text/live-dimension.ts`. Nothing is decomposed; the real equivalent is composing activation directions.
- **Influence scores**: from Gemini's decision-scoring API.

Verdict: the interaction design is sound; the mechanism is not what its name implies. Credit Spaceship Lime (activation steering on a local model) and spaceship-local (llama.cpp, with log-probability judgements).

## 3. Gap analysis

1. Steering directions and detection features have not been studied together on the same base/instruct pair, as attack and defence.
2. No one has tested whether a focus monitor driven by a self-report agrees with the measured causal importance of phrases.
3. Steering and detection of Chinese literary style are essentially unstudied, and ChangAn shows detectors fail on classical poetry.
4. No study compares knobs backed by activations with knobs backed by prompts on writer ownership, diversity and reactive writing.

## 4. Research agenda (`agenda.md`)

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

**Study 1: ML paper (ACL Rolling Review Feb 2027, or the EMNLP 2027 cycle)**

- Use the existing Qwen2.5-7B pair, which is strong in Chinese, on separately pinned research copies. A second model family is optional.
- RQ1: Does ablating the alignment signature lower Quick and Deep indexes and the baseline detectors when fluency and meaning are held fixed?
- RQ2: Do projection features onto the same directions recover detection without breaking the repo's subgroup gates (ESL and TOEFL high-band FPR ≤5%, human-essay high FPR ≤2%)?
- RQ3: Do the directions transfer between English and the Chinese register chosen by the researcher?
- RQ4: Compare self-report, attention or gradient attribution, and causal ablation as focus signals, and measure how well each agrees with the causal effect on the model's next tokens.
- Freeze memberships, seeds and hashes before inference, as in Phase 1.2. Raw texts stay in the research cache, never in logs or reports.

**Study 2: CHI 2028**

- Within-subjects design, bilingual participants. Three conditions:
  - Prompt-backed knobs with a self-reported focus monitor (a faithful Spaceship baseline)
  - Activation-backed knobs with a measured focus monitor
  - A no-AI control
- Measures: ownership, diversity across participants, reactive-writing behaviour, and perceived versus actual control.
- The tool is human-led and reflective, following the CHI 2026 results. It does not ghostwrite.
- Requires an academic partner for ethics approval, and an OSF preregistration.

**Chinese strand handoff**

Give the researcher a one-page decision checklist covering register, corpus licensing, contrastive-pair authoring and the human-rater protocol. Candidates: ChangAn, C-HAT-Bench, licensed modern prose, and Hong Kong student writing (which matches the zh-HK audience).

**Compute**

- M6: MLX, with hidden states taken from a patched forward pass, as the existing custom Falcon model does.
- RTX 5090: PyTorch hooks. Pause only `beat-ad-beta-backup-1`, log the pause and restore times, and verify the restore.
- Modal: backup only.
- Results are recorded per hardware backend.

**Dual-use policy**

Never ship alignment-signature ablation as a feature users can turn on. Publish the red-team findings with the defence. Any detector signal that comes out of RQ2 enters only as a new engine version through the existing release gates.

## 5. Architecture boundary (needs a refactor decision before any code)

- Research code goes in a new uv workspace package (for example `research/steer`, module `vibechecker_steer`). It owns a residual-stream backend seam with MLX and PyTorch implementations, direction extraction, interventions and attribution. Like `eval`, it imports `engine` only for scoring. The `LMBackend` and `PairBackend` interfaces in `engine/src/vibechecker_engine/backends/base.py` stay unchanged.
- A product writing tool would conflict with the current rule in `AGENTS.md` that the app talks only to the inference service and Supabase. It should build on the multi-product monorepo restructure in AutoCUSIS's RFC 007, run as its own service, and add a privacy addendum to RFC-006 for drafts. Write it as its own RFC after Study 1, using the next free number after AutoCUSIS's 007 and 008 (currently 009).
- The CUHK course scheduler is out of scope here.

## Timeline (staged)

- Dec 2026: review, bibliography, preregistration, researcher picks the Chinese register.
- Jan 2027: Study 1 experiments.
- Feb 2027: ACL Rolling Review submission, with EMNLP 2027 as the fallback.
- Spring 2027: ethics approval through a partner, then the writing-service RFC and the prototype.
- Summer 2027: Study 2.
- Sept 2027: CHI 2028 submission.