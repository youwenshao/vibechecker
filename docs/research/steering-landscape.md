# Steering, latent behaviour and detection: literature review

**Reviewed 24 November 2026.** This review supports the [research agenda](agenda.md). Every source is in [references.bib](references.bib) with its venue and DOI or URL. Venues are named in each citation, and "preprint" marks work that has not been peer-reviewed. We searched the ACL Anthology, OpenReview, PMLR, the ICLR proceedings, arXiv and the ACM Digital Library through Crossref. A statement that we found no study is bounded by that search and must be rechecked before submission.

## Summary

The claim that post-training brings out behaviour already learned in pretraining holds for style, register, persona and output diversity. Much of that change is low-dimensional and visible in activations. It holds partly for factual knowledge, which can be located and edited, though not always where localization points. It does not hold for new skills such as code or mathematics, which need full fine-tuning or more data.

Activation steering works for traits and style. Prompting is still the strongest general baseline, steering vectors behave unevenly across inputs, and several vectors interfere when combined. Attention maps and a model's own account of its focus are not faithful explanations until an intervention confirms them.

Detection and steering meet in one object. A Binoculars-style detector compares a base model with its instruct counterpart through their next-token distributions. Signature ablation removes the residual-stream direction that separates the two during generation, and it lowers detection rates. VibeChecker's Deep path runs that kind of pair on Qwen2.5-7B. On Qwen2.5-7B, the ablation cut a Binoculars detector's flag rate by 26 points.

Spaceship is a sound interaction design built on prompting. Its "attention" and "eigenvector" features are metaphors in the original code. A community fork implements them with real activation steering but has not evaluated them.

Each section below states a claim and a verdict, then the evidence for and against and what it means for us. The verdicts are supported, partly supported and not supported.

## 1. Behaviour change needs only a small part of the model

**Verdict: supported when adaptation reuses an existing ability, not when it adds a new domain.**

Fine-tuning has a low intrinsic dimension. Optimizing 200 parameters, randomly projected into the full space, reaches 90% of full fine-tuning performance on MRPC with RoBERTa, and larger models have lower intrinsic dimension. [Aghajanyan et al., ACL 2021](https://doi.org/10.18653/v1/2021.acl-long.568)

LoRA freezes the weights and trains low-rank updates. It matches or beats full fine-tuning across several models while training about 10,000 times fewer parameters than full fine-tuning of GPT-3 175B. [Hu et al., ICLR 2022](https://openreview.net/forum?id=nZeVKeeFYf9)

Weight differences behave like directions. Subtracting pretrained weights from fine-tuned weights gives a task vector that can be added to install a behaviour or negated to remove it. [Ilharco et al., ICLR 2023](https://openreview.net/forum?id=6t0Kwf8-jrj)

Pruning can remove a behaviour outright. The regions critical to safety alignment are sparse, about 3% of parameters and 2.5% of rank, and removing them disables safety while largely preserving utility. This is the clearest evidence for the pruning half of the claim. The behaviour is found and removed rather than retrained. [Wei et al., ICML 2024](https://proceedings.mlr.press/v235/wei24f.html)

The lottery ticket hypothesis is often cited here, but it concerns sparse subnetworks trained from initialization. It is an analogy for sparsity, not evidence about pretrained language models. [Frankle & Carbin, ICLR 2019](https://openreview.net/forum?id=rJl-b3RcF7)

Against the claim: on programming and mathematics, LoRA substantially underperforms full fine-tuning. Full fine-tuning learns perturbations with ranks 10 to 100 times higher than typical LoRA configurations, though LoRA forgets less outside the target domain. [Biderman et al., TMLR 2024](https://openreview.net/forum?id=aloEru2qCG)

A preprint finds that math, code and multihop reasoning keep improving as a power law in the number of fine-tuning examples. For math and multihop reasoning, a handful of examples aligns style without saturating the benchmarks. [Raghavendra et al., 2024, preprint](https://arxiv.org/abs/2410.03717)

**For us:** a change of register or style is the cheap case. A claim that steering "unlocks" Chinese literary proficiency needs a test that separates style from skill. The agenda's Chinese strand specifies that test.

## 2. Behaviour and knowledge sit in identifiable components

**Verdict: partly supported. Localization is real, but it does not reliably say where to intervene.**

Knowledge attribution finds feed-forward neurons in BERT whose activation tracks the expression of a fact. Editing those neurons updates or erases the fact. [Dai et al., ACL 2022](https://doi.org/10.18653/v1/2022.acl-long.581)

Causal tracing locates factual recall in mid-layer MLP modules at the subject's tokens. A rank-one edit there (ROME) changes a fact while keeping both specificity and generalization. MEMIT extends this to thousands of edits. [Meng et al., NeurIPS 2022](https://doi.org/10.52202/068431-1262) · [Meng et al., ICLR 2023](https://openreview.net/forum?id=MkbcAHIYgyS)

Proficiency in a particular language depends largely on a small set of neurons, mostly in the top and bottom layers. Activating or deactivating them changes the output language. [Tang et al., ACL 2024](https://doi.org/10.18653/v1/2024.acl-long.309)

Against the claim: causal tracing says little about which MLP layer is best to edit. The layer chosen for the edit predicts success better than the localization result. [Hase et al., NeurIPS 2023](https://openreview.net/forum?id=EldbUlZtbd)

Localization itself depends on method choices. In activation patching, the metric and the corruption method can change which components appear important. [Zhang & Nanda, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/06a52a54c8ee03cd86771136bc91eb1f-Abstract-Conference.html)

**For us:** language-specific components may sit in different layers from stylistic ones, which RQ3 tests. A claim that a behaviour lives somewhere must be backed by an intervention, not only by an attribution map.

## 3. Post-training selects behaviour that pretraining made available

**Verdict: supported for style, persona and diversity. Partly supported for reasoning. Not supported for abilities the base model never learned.**

LIMA reaches strong instruction following from 1,000 curated examples. Its responses were equivalent to or preferred over GPT-4's in 43% of comparisons. [Zhou et al., NeurIPS 2023](https://openreview.net/forum?id=KBMOKmX2he)

Base and aligned models decode identically at most token positions. The shift concentrates on stylistic tokens, and three in-context examples (URIAL) align a base model about as well as SFT or RLHF. [Lin et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/6bcbb4a501dbad0eba1b660c1a55318c-Abstract-Conference.html)

In-context examples plus semantic hints recover aligned behaviour from base models. The same study attributes much of the reported diversity loss to quality control and to aggregating information into longer answers. [Lake et al., NAACL 2025](https://doi.org/10.18653/v1/2025.naacl-long.346)

Mechanistic studies agree. Fine-tuning strengthens the entity-tracking circuit already present in the base model rather than building a new one. [Prakash et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/2082273791021571c410f41d565d0b45-Abstract-Conference.html)

In controlled settings, fine-tuning learns a thin "wrapper" over existing capabilities, and further fine-tuning can quickly revive what the wrapper hid. [Jain et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/29b5de0a8925cb4920d9c64542108335-Abstract-Conference.html)

For reasoning, the answer depends on training. Across nine base/thinking pairs, a hybrid that steers the base model recovers about 76% of the gap to RL-trained thinking models but only 11% of the gap to SFT-distilled ones. RL mostly teaches when to use existing mechanisms; distillation installs new ones. [Venhoff et al., ICML 2026](https://proceedings.mlr.press/v306/venhoff26a.html)

The closest result to the "phenotype" framing is a preprint covering six base/post-trained pairs. Probes on the models separated human from AI-written German texts well, and so did simple word n-gram classifiers. The models' own answers did not, and often ordered the texts inversely. Post-training lowered the sensitivity of the answers by Δd′ = −0.34 on average across model families. [Laubrock, 2026, preprint](https://arxiv.org/abs/2611.26584)

Output diversity is the latent property that matters most for a creative tool:

- RLHF reduces output diversity compared with SFT. [Kirk et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/5a68d05006d5b05dd9463dd9c0219db0-Abstract-Conference.html)
- Base models beat their aligned versions at random generation, mixed-strategy games and creative writing, where aligned models prioritize pleasant writing over originality. [West & Potts, COLM 2025](https://openreview.net/forum?id=vqN8uom4A1)
- Typicality bias in preference data drives mode collapse. Asking the model to verbalize a distribution over responses increases creative-writing diversity 1.6 to 2.1 times. [Zhang et al., ICML 2026](https://proceedings.mlr.press/v306/zhang26hy.html)
- Writing with InstructGPT reduced essay diversity, while writing with base GPT-3 did not, mainly because the model's own contributions were less diverse. [Padmakumar & He, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/02dec8877fb7c6aa9a79f81661baca7c-Abstract-Conference.html)

Against the claim: in model organisms with password-locked capabilities, prompting elicited the hidden capability on multiple-choice questions and steering did not. Only fine-tuning elicited it for code generation. [Hofstätter et al., ICML 2025](https://proceedings.mlr.press/v267/hofstatter25a.html)

The scaling preprint in Section 1 also reports that post-training can integrate new knowledge, and Venhoff et al. find distillation installs new mechanisms.

Lake et al. and West & Potts seem to disagree about what alignment costs, but they measure different things. Lake et al. measure the information in answers to task-oriented questions and set other notions of diversity aside. West & Potts measure unpredictability and originality.

**For us:** the hypothesis is best supported for exactly what a creative tool wants back, which is stylistic range. It is weaker for knowledge-area proficiency. Our Chinese experiment therefore asks whether steering or base-model sampling improves expert-rated literary quality, or only variety.

## 4. Activations can steer traits and style at inference time

**Verdict: supported, within the limits in Section 5.**

The lineage starts with plug-and-play language models (PPLM), which push hidden states with gradients from small attribute models during decoding. [Dathathri et al., ICLR 2020](https://openreview.net/forum?id=H1edEyBKDS)

Steering vectors extracted from a frozen decoder regenerate target sentences at over 99 BLEU and support unsupervised sentiment transfer. [Subramani et al., Findings ACL 2022](https://doi.org/10.18653/v1/2022.findings-acl.48)

Activation addition adds the difference between activations for a contrasting pair of prompts. [Turner et al., 2023, preprint](https://arxiv.org/abs/2308.10248)

Contrastive activation addition (CAA) averages that difference over many pairs and steers behaviours in Llama 2. [Rimsky et al., ACL 2024](https://doi.org/10.18653/v1/2024.acl-long.828)

Inference-time intervention shifts a few attention heads along truthful directions and raises Alpaca's TruthfulQA truthfulness from 32.5% to 65.1%. [Li et al., NeurIPS 2023](https://openreview.net/forum?id=aLLuYpn83y)

Representation engineering reads and controls concepts through population-level representations. [Zou et al., 2023, preprint](https://arxiv.org/abs/2310.01405)

Representation fine-tuning (ReFT) learns interventions on hidden states and is 15 to 65 times more parameter-efficient than LoRA. [Wu et al., NeurIPS 2024](https://openreview.net/forum?id=fykjplMc0V)

Refusal in many chat models is mediated by a single residual-stream direction, and projecting it out disables refusal. Signature ablation in Section 7 follows the same template. [Arditi et al., NeurIPS 2024](https://openreview.net/forum?id=pH3XAQME6c)

Persona vectors for traits such as evil, sycophancy and a propensity to hallucinate do more than steer. They track personality shifts during deployment, predict the shifts fine-tuning will cause and flag the training data responsible. [Chen et al., NeurIPS 2026](https://openreview.net/forum?id=QvUJ3iQrY6)

The linear representation hypothesis now has a formal statement. Its two notions of linear representation correspond to probing and to steering, under a causal inner product. [Park et al., ICML 2024](https://proceedings.mlr.press/v235/park24c.html)

Contrast-consistent search finds truth directions without labels and beats zero-shot accuracy by 4% on average. [Burns et al., ICLR 2023](https://iclr.cc/virtual/2023/poster/11480)

Sparse autoencoders decompose activations into interpretable features and scale to 16 million latents on GPT-4. [Huben et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/1fa1ab11f4bd5f94b2ec20e794dbfa3b-Abstract-Conference.html) · [Gao et al., ICLR 2025](https://proceedings.iclr.cc/paper_files/paper/2025/hash/42ef3308c230942d223c411adf182c88-Abstract-Conference.html)

Clamping such features changes Claude 3 Sonnet's behaviour. Much of the public enthusiasm for steering traces to this report, which was not peer-reviewed. [Templeton et al., 2024, not peer-reviewed](https://transformer-circuits.pub/2024/scaling-monosemanticity/index.html)

Three 2026 papers address literary style directly:

- Per-aspect contrastive directions for authorship style share a common backbone but conflict on aspect-specific residuals, which is why naive averaging fails. Interference-aware aggregation (A3S) improves multi-aspect style transfer. [Tran et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.2669)
- LiteraryBigFive derives five interpretable axes, such as Classicism and Emotionality, from activation contrasts between author-written and neutral passages. Its authors note that the axes come mainly from English literary classics. [Zhang et al., Findings EMNLP 2026](https://doi.org/10.18653/2026.findings-emnlp.334)
- Single-layer steering of Llama 3.1 8B Instruct either elevates register without estrangement or reaches estrangement as coherence collapses. Dual-layer steering at layers 13 and 14 keeps both. Prompting for fragmentation produced conventional devices. Steering produced intact sentences whose content contradicts itself.
  - LLM evaluators produced the main scores.
  - Six readers, blind to condition, rated the dual-steered stories stranger than the prompted ones, 3.75 against 3.46 on a five-point scale. The authors treat this reading as a qualitative probe.

  [Vechtomova et al., ICCC 2026](https://computationalcreativity.net/iccc26/papers/ICCC26_paper_88.pdf)

**For us:** the estrangement result is the clearest published case of steering producing what prompting does not. It is also an effect a literary researcher can judge better than an automatic metric.

## 5. Steering is a reliable control that composes

**Verdict: not supported as a general claim.**

AxBench compared methods on Gemma-2 2B and 9B, scoring each by the harmonic mean of concept presence, instruction following and fluency:

- Prompting averaged 0.894, ahead of LoReFT at 0.741, SFT at 0.676 (run on 2B only) and LoRA at 0.615.
- Among representation methods, ReFT-r1 scored 0.543, difference-in-means 0.239 and sparse autoencoders 0.165. PCA directions scored 0.105.
- For concept detection the order reverses. Difference-in-means averaged 0.942 AUROC, among the best methods.

[Wu et al., ICML 2025](https://proceedings.mlr.press/v267/wu25a.html)

That asymmetry matters for Study 1. A simple direction can be a good detector even when it is a weak steerer.

Steerability varies widely across inputs, spurious biases contribute to it, and some concepts fail under reasonable prompt changes. [Tan et al., NeurIPS 2024](https://openreview.net/forum?id=v8X70gTodR)

Adversarial perturbations of the input cut directional robustness by up to 64%. The best layer chosen on clean inputs moves by up to 17 positions under perturbation. [Le & Le, Findings EMNLP 2026](https://doi.org/10.18653/2026.findings-emnlp.1124)

Combining several steering vectors produces non-additive, position-dependent shifts. Adjusting each vector's magnitude at every generation step reduces the interference. [Hong et al., Findings EMNLP 2026](https://doi.org/10.18653/2026.findings-emnlp.1024)

Two attribute vectors do compose when each is injected at its own best layer, and the vectors are approximately orthogonal. Language steering works best in earlier layers and abstract behaviours in middle layers. [Kang et al., BlackboxNLP 2026](https://doi.org/10.18653/2026.blackboxnlp-1.38)

**For us:** a panel of knobs combines several directions at once, which is the hard case. Per-layer placement and interference-aware magnitudes are prerequisites. The prompt-backed condition in Study 2 is a strong baseline, not a strawman.

## 6. Attention maps and self-reports show what a model relies on

**Verdict: not supported by default. Both need a causal check.**

Attention weights often correlate weakly with gradient-based importance. Very different attention distributions can produce the same prediction. [Jain & Wallace, NAACL 2019](https://doi.org/10.18653/v1/N19-1357)

A reply showed that the conclusion depends on the test, and attention can carry meaningful information under stricter ones. [Wiegreffe & Pinter, EMNLP-IJCNLP 2019](https://doi.org/10.18653/v1/D19-1002)

Raw attention mixes information across layers. Attention rollout and attention flow correlate better with ablation and gradient importance. [Abnar & Zuidema, ACL 2020](https://doi.org/10.18653/v1/2020.acl-main.385)

Chain-of-thought explanations leave out features that bias the answer. When models were biased toward wrong answers on 13 BIG-Bench Hard tasks, accuracy fell by as much as 36%. [Turpin et al., NeurIPS 2023](https://openreview.net/forum?id=bzs4uPLXvi)

Whether self-explanations are faithful depends on the explanation type, the model and the task, so they should not be trusted by default. [Madsen et al., Findings ACL 2024](https://doi.org/10.18653/v1/2024.findings-acl.19)

Faithfulness can be measured:

- ERASER scores whether a rationale is sufficient for the prediction and whether removing it changes the prediction (comprehensiveness). [DeYoung et al., ACL 2020](https://doi.org/10.18653/v1/2020.acl-main.408)
- Integrated gradients attributes a prediction to its inputs under stated axioms. [Sundararajan et al., ICML 2017](https://proceedings.mlr.press/v70/sundararajan17a.html)
- Activation patching has documented best practices. [Zhang & Nanda, ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/06a52a54c8ee03cd86771136bc91eb1f-Abstract-Conference.html)

Real attention steering also exists. PASTA (Post-hoc Attention STeering Approach) reweights a small set of heads toward spans the user marks and improves LLaMA-7B accuracy by 22% on average. [Zhang et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/b99d6cc40b05809c3d84b57a165448cd-Abstract-Conference.html)

**Name collision.** Two unrelated methods are called PASTA. Zhang et al. (ICLR 2024) steer attention. Anand et al. (EMNLP 2026) ablate the post-training alignment signature. These documents and our papers call the first *attention steering* and the second *signature ablation*.

**For us:** a focus display claims causal importance. A self-report must be checked against interventions before an interface presents it as attention, which RQ4 does.

## 7. Post-training leaves a detectable signature, and the signature can be removed

**Verdict: supported. This is where detection and steering meet.**

### Zero-shot detection

- DetectGPT scores the curvature of the log-probability function and raised AUROC on GPT-NeoX fake news from 0.81 to 0.95. [Mitchell et al., ICML 2023](https://proceedings.mlr.press/v202/mitchell23a.html)
- Fast-DetectGPT replaces perturbation with sampling. It improves on DetectGPT by about 75% in relative terms and runs 340 times faster. [Bao et al., ICLR 2024](https://proceedings.iclr.cc/paper_files/paper/2024/hash/6b8c6f846c3575e1d1ad496abea28826-Abstract-Conference.html)
- Binoculars contrasts two closely related models and detects over 90% of ChatGPT samples at a 0.01% false-positive rate without training data. [Hans et al., ICML 2024](https://proceedings.mlr.press/v235/hans24a.html)

Deep uses a Binoculars-style pair, with the base model as observer and the instruct model as performer. [RFC-003](../rfcs/003-models-and-memory.md)

### Bias and robustness

- Detectors misclassify non-native English writing as AI-generated. Simple prompting both reduces that bias and bypasses the detectors. [Liang et al., Patterns 2023](https://doi.org/10.1016/j.patter.2023.100779)
  - Our gates cap the high-band false-positive rate for ESL and TOEFL essays at 5% each. [Phase 1.2 gates](../plans/phase-1.2.md)
- The DIPPER paraphraser drops DetectGPT's detection rate from 70.3% to 4.6% at a 1% false-positive rate. Retrieval over the provider's own generations restores detection. [Krishna et al., NeurIPS 2023](https://openreview.net/forum?id=WbFhFvjjKj)
- RAID spans over 6 million generations from 11 models, 8 domains, 11 attacks and 4 decoding strategies, and detectors are easily fooled across it. [Dugan et al., ACL 2024](https://doi.org/10.18653/v1/2024.acl-long.674)
- Multilingual benchmarks show the same generalization problem. On M4, detectors fail on unseen domains and generators. HC3 provides an English and Chinese comparison corpus. [Wang et al., EACL 2024](https://doi.org/10.18653/v1/2024.eacl-long.83) · [Guo et al., 2023, preprint](https://arxiv.org/abs/2301.07597)
- Watermarking is the alternative provenance signal, but it needs the generator's cooperation. [Kirchenbauer et al., ICML 2023](https://proceedings.mlr.press/v202/kirchenbauer23a.html)

### The signature

Anand et al. generate base and aligned continuations from the same human-written prefixes, including college essays. The aligned continuations are less similar to human-corpus text and flagged more often.

They estimate the direction from 25 calibration examples. It is the normalized difference between the aligned and base models' mean residual states over their own generated tokens. Directions from 100 examples had cosine 0.92 to 0.96 with the 25-example directions across four models. During decoding they project the direction out at a layer chosen by a sweep that scores each layer with the Pangram detector.

Across 11 aligned models:

- Pangram's flag rate fell by 73.2 to 98.0 points for 8 models.
- Binoculars' rate fell for 10 of 11 models, and the ImBD and RAIDAR detectors fell for all 11.

For Qwen2.5-7B, the drops were 87.2 points on Pangram, 26.0 on Binoculars, 14.4 on ImBD and 12.1 on RAIDAR. OLMo-3-7B-Instruct and Tulu-3-8B-RLVR resisted, with Pangram drops of at most 6.0 points.

Random directions mostly did not reproduce the effect. The authors took the best of five random directions orthogonal to the signature, with the same hook and seed, on 125 held-out prompts per model. For Qwen2.5-7B, Binoculars fell 0.8 points under the random direction against 32.0 under the signature. Binoculars was the exception for Qwen2.5-1.5B, where a random direction moved it slightly more (8.0 against 7.2 points).

An LLM judge rated ablated text below the aligned model's and well above the base model's for fluency and relevance.

[Anand et al., EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.708)

Other evasion and defence results:

- **Black-box style humanization (MASH).** Style-injection fine-tuning, preference optimization and inference-time refinement reach a 92% average attack success rate across 6 datasets and 5 detectors. Adversarial training on MASH outputs cut that to near zero but lowered accuracy on clean samples by 18.7% on average. [Gu et al., Findings ACL 2026](https://doi.org/10.18653/v1/2026.findings-acl.1487)
- **Stylistic fingerprints.** Attacks from prompt engineering to detector-guided optimization degrade standard detectors but leave stylistic fingerprints that few-shot style detectors catch. A paraphraser optimized toward specific human styles evades every detector tested, yet the classes separate again as more documents per author are analysed. [Rivera Soto et al., ICML 2026](https://proceedings.mlr.press/v306/rivera-soto26a.html)
- **Steering-vector detection (SV-Detect).** Per-layer human-versus-AI directions in a frozen language model give projection features. A light classifier on those features stays strong across domains, source models and editing attacks. [Vishnyakov & Gaintseva, EMNLP 2026](https://doi.org/10.18653/2026.emnlp-main.2161)
- **Steering as a watermark.** A steering-based watermark lost to the standard logit-based watermark (KGW): AUC 0.65 against 0.81 under sentence paraphrase at matched fluency. A random direction was as detectable as a meaningful one, which points to a global, content-independent shift. [Pletenev, 2026, preprint](https://arxiv.org/abs/2610.17810)
- **Features over answers.** The result in Section 3 supports reading features, whether from a model's representations or from simpler classifiers, rather than asking the model. [Laubrock, 2026, preprint](https://arxiv.org/abs/2611.26584)

### Chinese

ChangAn holds 30,664 classical poems. 10,276 are by 282 modern authors, collected from Xiaohongshu, Baidu Tieba and published anthologies, and 20,388 come from DeepSeek-V3.2, GPT-4.1, Kimi-K2 and Doubao Seed-1.6.

- Every decision-based detector failed.
- A critique-driven refinement prompt modelled on 推敲 cut the average AUROC of probability-based detectors from 80.93% to 71.10%.
- A fine-tuned RoBERTa remained the strongest detector, falling from 97.69% to 92.38%.
- The generating models could not recognize their own poems.

[Li et al., ACL 2026](https://doi.org/10.18653/v1/2026.acl-long.245)

C-HAT-Bench links 5,000 human texts in news, law, Q&A, encyclopedia and literature to over 240,000 variants from six models. Its literature domain is 1,000 passages from 102 modern literary works.

- Across 21 detectors, mean AUROC was 12.0% lower for collaborative production than for plain continuation, and the worst detector fell by 44.4% in relative terms.
- Literature was the hardest target domain when detectors were trained on other domains.

[Yang et al., 2026, preprint](https://arxiv.org/abs/2609.32770)

**For us:** the aligned-minus-base difference plays three roles:

1. Deep's pair reads it through next-token distributions.
2. Projected out during generation, it is an evasion attack.
3. Read as a projection, it is a candidate detection feature.

VibeChecker runs a 4-bit Qwen2.5-7B pair on Metal. Qwen2.5-7B is one of the eight models whose Pangram rate fell by more than 73 points under signature ablation. This is Gap 1.

## 8. AI co-writing changes agency, diversity and critical thinking

**Verdict: supported, with effects that depend on the interaction design. Human-led, reflective modes preserve what model-led modes erode.**

CoAuthor recorded 63 writers across 1,445 sessions with GPT-3. Wordcraft built story editing around open-ended model controls. [Lee et al., CHI 2022](https://doi.org/10.1145/3491102.3502030) · [Yuan et al., IUI 2022](https://doi.org/10.1145/3490099.3511105)

An opinionated assistant shifted both the opinions people expressed in their writing and their attitudes in a later survey (N = 1,506). [Jakesch et al., CHI 2023](https://doi.org/10.1145/3544548.3581196)

Access to AI ideas improved individual stories, especially from less creative writers, but made the stories more similar to each other. Section 3 gives the matching result for instruction-tuned models. [Doshi & Hauser, Science Advances 2024](https://doi.org/10.1126/sciadv.adn5290)

Users do not feel they own AI-generated text yet still declare themselves its authors. More influence over the text raised their sense of ownership (n = 30 and n = 96). [Draxler et al., TOCHI 2024](https://doi.org/10.1145/3637875)

Across 319 knowledge workers and 936 examples, confidence in AI predicted less critical thinking and self-confidence predicted more. [Lee et al., CHI 2025](https://doi.org/10.1145/3706598.3713778)

A small EEG study (54 participants, 18 in the crossover session) found the weakest neural connectivity and the lowest reported ownership in the LLM group. [Kosmyna et al., 2025, preprint](https://arxiv.org/abs/2506.08872)

A model-led mode that rewrote ideas raised idea quality but reduced diversity and perceived ownership. Reflective, human-led modes raised quality while preserving both (N = 486, replicated with N = 640). [Maier et al., CHI 2026](https://doi.org/10.1145/3772318.3791185)

Reading and judging suggestions displaced writers' own ideation. Writers did not notice the AI's influence and still felt in control (19 interviews, 1,291 sessions). [Bhat et al., CHI 2026](https://doi.org/10.1145/3772318.3791529)

Three systems with similar functions but agentic, tool-like or magical metaphors gave writers different conceptions of agency and ownership (n = 18). [Carrera et al., CHI 2026](https://doi.org/10.1145/3772318.3791952)

In a Wizard-of-Oz study, where a human wizard played the AI, proactive suggestions raised creativity and speed. More AI involvement lowered perceived agency, and stronger inspiration softened that trade-off. [Yin et al., CHI 2026](https://doi.org/10.1145/3772318.3790848)

NarrativeLoom has ten AI personas propose alternatives and the writer select among them, following the blind variation and selective retention (BVSR) model. It improved expert ratings on every Torrance creativity dimension (50 participants). [Ma et al., CHI 2026](https://doi.org/10.1145/3772318.3790416)

**For us:** the writing tool's premise, that ideas should flow without outsourcing the thinking, matches the human-led, reflective modes. Bhat et al. show that felt control and actual influence can diverge, and Study 2 measures both.

## 9. Spaceship assessment

We reviewed [chuanqisun/spaceship](https://github.com/chuanqisun/spaceship/tree/e567943134da28e337ccab6662e5a11fa4869fed) at commit `e567943` (23 November 2026) and two community variants. [Sun, 2026, software](https://github.com/chuanqisun/spaceship)

The README calls itself a conjecture: "In the near future, LLM and Decision Models will reach 60 FPS interactivity." It demonstrates four interactions it calls plausible and desirable:

- a focus monitor
- an attention lock
- future vector steering, which would "decompose the task into eigenvectors"
- realtime regeneration

Live mode works as follows:

| Feature | Live-mode implementation | Technique the name suggests |
| --- | --- | --- |
| Focus monitor | [`live-attention.ts`](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-attention.ts) asks `gpt-oss-120b` on Cerebras to pick the phrases "the very next words depend on most" | Attention or attribution maps |
| Attention lock | [`live-completion.ts`](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-completion.ts) lists locked phrases as key phrases in the prompt | Attention steering |
| Future vector steering | [`live-dimension.ts`](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-dimension.ts) offers up to five of nine fixed axes; the knob becomes a value plus Strong, Moderate or Slight in the prompt | Steering vectors or principal components |
| Influence, relevance, realization | [`live-influence.ts`](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-influence.ts), [`live-relevance.ts`](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-relevance.ts) and [`live-realization.ts`](https://github.com/chuanqisun/spaceship/blob/e567943134da28e337ccab6662e5a11fa4869fed/src/text/live-realization.ts) ask a separate Gemini decision model (`gemini-decision-1`) for four-level influence and relevance scores, and for a yes-or-no confidence that a sentence delivered a control | Attribution and an independent check of control |
| Realtime regeneration | Speculative generation with cache invalidation | None; systems engineering |

The nine axes are tension, resolution, pace, mode, focus, tone, distance, fortune and surprise.

No attention weight is read or changed, and no vector or eigenvector is computed. "Attention" is the generator's self-report, "steering" is prompt instructions, and influence and realization are a second model's judgements.

That choice is defensible. AxBench finds prompting the strongest steering method, and PCA directions, the literal eigenvectors, scored 0.105. Prompting is also the only option on a hosted model without activation access.

The names still matter. Writers will read "attention" as what the model actually uses. Self-reports are not reliably faithful (Section 6), interface metaphors shape perceived agency (Carrera et al.), and felt control can diverge from real influence (Bhat et al.). A tool should either measure what it names or rename it.

The interaction design fits the evidence. Scrubbing between alternative continuations is variation and selection in the sense of NarrativeLoom, and the knobs keep the writer leading, as in Maier et al.'s human-led modes. The realization check, which asks whether a sentence delivered a control, resembles AxBench's judged concept score and is the right thing to measure.

[Spaceship Local](https://github.com/philippe-page/spaceship/tree/ac5bf53258676734c67553109d197910aeaadbf7) by philippe-page, deployed as [Spaceship Lime](https://spaceship-lime.vercel.app/), implements the names. Reviewed at commit `ac5bf53`, it runs LFM3 1.7B or Qwen3.5 2B in the browser on WebGPU:

- **Knobs.** CAA vectors from eight fixed story openings are added to the residual stream at layers 6 to 11 of 24. The gain is 0.12 of the residual norm, "tuned by eye until the strongest push still wrote grammatical prose".
- **Attention lock.** It adds a bias to attention scores in the full-attention layers. The author reports little effect on Qwen3.5 until about four times the bias.
- **Focus monitor.** It reads attention weights, each head weighted by its output gate.
- **Inside view.** An unsteered copy runs on the same random draws and marks the tokens steering changed.

The author notes that its realization readout is not independent, because the same vector writes and reads the text. The engine has been exercised on one Apple Silicon machine, and the README reports no quantitative or user evaluation. [Engine notes](https://github.com/philippe-page/spaceship/blob/ac5bf53258676734c67553109d197910aeaadbf7/src/engine/README.md)

[spaceship-local](https://github.com/cocktailpeanut/spaceship-local/tree/da1d273032e0339b188d6109e3b51a4b184d4c9e) by cocktailpeanut runs the original on Qwen3.5 2B through llama.cpp. It remains prompt-based and reads scores from token probabilities instead of the Gemini decision model.

**Verdict:** Spaceship is well grounded as an HCI design probe, but it is not an ML method. Each named mechanism exists in peer-reviewed work. The original does not use them, and the fork that does has not tested whether they serve writers better than prompts. That comparison is Gap 4.

We adopt two ideas from the fork:

- Comparing each steered generation with an unsteered generation on the same random draws gives a clean per-token measure of what a knob changed.
- An independent judge, not the steering vector itself, must decide whether a control was delivered.

## 10. Gaps and what we can contribute

### Gap 1: attack and defence on one direction under deployment gates

Signature ablation evades detectors, projection features detect machine text under shift, stylistic fingerprints survive attacks, features outperform the model's own answers, and steering leaves a global shift (Section 7).

We found no study that:

- tests whether representation features recover detection of signature-ablated text;
- relates the signature direction to the base-versus-instruct gap that Binoculars-style detectors score;
- checks whether human subgroups, non-native writers in particular, project onto the signature. If they do, a projection feature would amplify the bias Liang et al. reported.
- tests whether the direction survives the 4-bit quantization used in deployment.

We are placed to do this. Our detector already runs the affected Qwen2.5-7B pair, with frozen fairness gates, ESL and TOEFL cohorts and cross-backend parity tooling.

### Gap 2: faithful focus displays in writing tools

Self-explanations are unreliable, attention is not an explanation without a check, and the metrics to test both exist (Section 6).

We found no evaluation of focus displays for long-form creative continuation that compares self-reports, attention or gradient attribution, and causal ablation. Spaceship ships a self-report and the fork ships attention weights, and neither is validated.

The measurement is cheap on our pair, and Study 2's measured-focus condition depends on it.

### Gap 3: Chinese literary register

Detectors fail on classical poetry, especially after 推敲-style refinement, and literature is the hardest target domain for Chinese detectors trained on other domains (Section 7). Published style-steering axes come from English sources. Language-specific components sit in the top and bottom layers (Tang et al.), and language steering works best in earlier layers (Kang et al.).

Two questions remain open:

- whether signature and style directions transfer between English and a Chinese literary register;
- whether steering or base-model sampling surfaces Chinese literary ability that instruct models suppress, judged by expert raters rather than automatic metrics.

Our team includes a Chinese Literature researcher who can author contrastive pairs and lead the ratings. Qwen2.5 is strong in both languages. [Qwen Team, 2024, preprint](https://arxiv.org/abs/2412.15115)

### Gap 4: the mechanism behind the knob, with the interface held constant

The interaction mode changes quality, diversity and ownership (Section 8). Prompting wins automatic steering benchmarks (Section 5), and steering produces qualitatively different text in at least one literary register (Section 4).

We found no controlled study that varies only whether the knobs are backed by prompts or by activations, under an identical interface. Such a study would measure ownership, diversity, reactive writing and the gap between perceived and actual control.

We are building this product and can recruit bilingual writers through an academic partner who provides ethics review.

### From gaps to studies

| Gap | Study |
| --- | --- |
| 1. One direction, attack and defence | Study 1, RQ1 and RQ2 |
| 2. Faithful focus displays | Study 1, RQ4 |
| 3. Chinese literary register | Study 1, RQ3, and the Chinese strand of Study 2 |
| 4. Mechanism behind the knob | Study 2 |

[Research agenda](agenda.md) · [Bibliography](references.bib)
