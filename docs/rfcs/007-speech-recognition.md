# RFC 007 · Speech recognition for English lectures

Pre-registered on 24 November 2026, before candidate inference or scoring. This protocol governs the Phase 3 release decision. Record any change in a new protocol revision before running the affected split.

## Candidates

| Hosted candidate | API configuration to freeze |
|---|---|
| [ElevenLabs Scribe v3](https://elevenlabs.io/docs/overview/models#scribe-v3) | Recorded audio, `scribe_v3`, word timestamps and keyterms |
| [AssemblyAI STT-3.7](https://www.assemblyai.com/blog/assemblyai-stt-3-7-research) | Recorded audio, `assemblyai-stt-3-7` |
| [Gemini 3.5 Transcribe](https://ai.google.dev/gemini-api/docs/pricing/) | `gemini-3.5-transcribe` via the recorded-audio Interactions API |
| [Soniox async v6](https://docs.soniox.com/stt/models) | `stt-async-v6`, terms in context, token timestamps |
| [Deepgram Nova-3](https://developers.deepgram.com/docs/keyterm) | English prerecorded Nova-3, with the returned model revision recorded |
| [Speechmatics Enhanced](https://docs.speechmatics.com/api-ref/batch/create-a-new-job) | English batch enhanced, with `additional_vocab` |
| [Azure LLM Speech September 2026](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/llm-speech) | Enhanced fast transcription, regional availability and returned revision recorded |
| [DeepSeek ASR](https://api-docs.deepseek.com/api/asr/) | `/v1/tools/asr`. The documented response has text and duration. Native word timings and glossary bias are unavailable, so score supported arms and record the missing capabilities. |

The self-hosted configurations are NVIDIA Nemotron 3.5 Transcribe 30B A4B, Qwen3-ASR 1.7B, IBM Granite Speech 5.0 2B, Cohere Transcribe 03-2026, NVIDIA Canary-Qwen 2.5B, NVIDIA Parakeet TDT 0.6B v2, Salesforce SOV-Transcribe-1, and OpenAI Whisper large-v3 as the baseline. Pin model repository and commit, runtime, decoding settings, accelerator and precision before evaluation. The [Open ASR Leaderboard](https://huggingface.co/spaces/hf-audio/open_asr_leaderboard) and [AppTek benchmark](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues) inform the shortlist. SOV-Transcribe-1's [model card](https://huggingface.co/salesforce-sovereign-intelligence/SOV-Transcribe-1) lists Apache 2.0. Check weights, dependencies and any port separately before deployment.

Run a matched MLX port on M6 and CUDA where available. Require an absolute micro-WER gap at most 0.01 and an absolute per-slice gap at most 0.02 on the same frozen fixtures, with both backends passing the timestamp gates. Record unsupported ports. Record any unavailable model, API feature or approved environment as missing evidence. An alternative configuration, including a forced aligner, is eligible only if named and frozen with the candidate and its full cost and latency measured.

## Audio and partitioning

The [corpus register](../../eval/asr/LICENSES.md) covers source rights and proposed coverage. Use 16 kHz mono PCM evaluation input, the same speech chunks, and the same reference and hand-checked subject glossary for every eligible model. Process only externally approved recordings with hosted providers. Freeze the full set of recordings eligible for a given comparison before invoking candidates. A model missing observations on that comparison is ineligible.

1. Create a private inventory with opaque recording, speaker and linked-session IDs. Use curator-confirmed identity links across corpora. Groups connected by speakers, sessions or duplicate audio stay together. Reserve 30% of eligible public connected groups for frozen tests using seed `20261124`, stratified where feasible. Record actual coverage and freeze membership before inference. The remaining public groups are development data.
2. Chinese-accented English, Indian-accented English, Scottish English, Southern US English and General American control use the source tags specified in the register. Report the CORAAL source breakdown separately when sample sizes allow. Annotate from documented speaker metadata or self-report. Unknown accents remain unclassified. Report NPTEL and Earnings21 separately as long-form evidence, with hand-corrected references and at least one contiguous two-hour recording for the latency gate.
3. Collect 20–30 separate, consented real lecture recordings from at least 20 speakers with human-verified English references, speaker metadata and permission for each intended processor. Freeze before revealing candidate results. The prospective cohort is scored once for the locked shortlist. Record the inventory digest and acquisition date in the report. Keep recordings, references and per-item predictions under ignored `eval/data/` or in the private evaluation store.
4. Compare candidates on dev, including separate glossary-off and glossary-on runs with the same preregistered terms. Record baseline and chosen configurations, hashes and tie-break inputs before opening the frozen sets. Once frozen, an infrastructure retry may repeat the identical call for an explicitly failed item. Changes to weights, prompts, thresholds or references require a new prospective set.

### Revision 1 · Prior development exposure

Recorded before any held-out inference. Include every prior development inventory when freezing a new comparison with overlapping sources. Keep publisher speaker and session identifiers stable across intakes, including excerpts, and connect matching audio hashes. Every group linked directly or transitively to a prior development recording stays in development. Apply the 30% split to the remaining eligible public groups. Keep the prior inventory hashes with the comparison record. Mark diagnostic-only material `development_only` in the intake. Prospective groups must be disjoint from earlier development recordings. This revision admits the OpenSLR Speechocean762 adult read-prompt sample for local development diagnostics. Using unexposed speakers from this corpus in a held-out comparison requires human verification of verbatim references and a protocol revision before inference.

### Revision 2 · Recorded room tone intake

Recorded before held-out inference. Admit the pinned BUT ReverbDB room tone clips only after a listener confirms room tone and the absence of speech or music in each clip. Keep one channel per capture and use the room as the linked group across sessions to prevent similar background acoustics entering both development and test. Apply the existing seeded split to the reviewed public groups. The existing 20-minute threshold applies to the resulting held-out silence arm, which requires independent reviewed groups beyond the current one-room intake. Hosted execution still requires explicit permission for each processor. [Source and reproduction](../../eval/asr/README.md#but-reverbdb-room-tone-review)

### Revision 3 · Prospective lecture consent

Record a curator-reviewed grant for each prospective recording before freezing the comparison. Bind the exact audio, human-verified reference, approved processors and validity dates to the frozen inventory. Recheck the current private consent register before using any prospective audio or predictions. Removing a grant, changing its scope or passing its last approved date prevents the cohort from being scored again. The report publishes only the date the cohort finished acquisition as consent metadata. [Intake and withdrawal procedure](../../eval/asr/README.md#prospective-lecture-intake)

### Revision 4 · Additional indoor room tone

Screen DEMAND's DKITCHEN, DLIVING, DWASHING and OOFFICE recordings using channel 01 of the publisher's 16 kHz edition. Review fixed one-minute windows from the first 300 seconds of each original. Admit only the windows a human reviewer confirms contain room background without speech or music. Link every window from the same environment in one group and apply the existing seeded split to the combined eligible inventory. Keep this intake local until the intended processor's use is approved. [Publisher methods and license](https://zenodo.org/records/1227121/files/DEMAND.pdf?download=1) · [Intake procedure](../../eval/asr/README.md#demand-indoor-room-tone-review)

### Revision 5 · Silence duration in the held-out split

Recorded before held-out recognition. The room-tone inventory can include the pinned E112 and D105 lecture-room captures after human listening. Keep the existing seeded assignment when it provides at least 20 minutes of held-out silence. When it falls short, swap the shortest selected silence-stratum group with the longest eligible development group in that stratum, using seeded order to break ties. Repeat whole-group swaps only as far as needed. Apply them only when the resulting test set reaches 20 minutes. Keep the seeded number of held-out groups and all exclusions for prior exposure. Leave other strata on their original assignments. This calculation uses reviewed recording durations and group links before any candidate runs. [Pinned lecture rooms](../../eval/asr/README.md#but-reverbdb-lecture-room-review)

### Revision 6 · Historical Southern speech development

Before recognizing DASS2019 clips, reserve four interviews by sampling the sorted publisher speaker IDs in the pinned 32-interview manifest using seed `20261124`. Include every staged turn for each reserved speaker. Use the original manual transcripts as development references. Compare local Parakeet INT8 and Whisper large-v3 FP16 on the same reserved audio with the shared decoder and VAD. Record WER, timing coverage and measured execution conditions. Keep these interviews and any later excerpts linked to them in development. The other interviews need listening review and source admission before entering a frozen test. This revision permits local development processing. [DASS2019 source terms](https://www.lap.uga.edu/Projects/DASS2019/readme_DASS2019.txt)

### Revision 7 · Long-form coverage in the held-out split

Record this rule before long-form held-out inference. Start with the seeded assignment and the silence adjustment. Among eligible public groups, find the smallest addition that covers every available missing long-form requirement. The requirements are NPTEL with both verified reference windows, Earnings21 with both verified windows, and one continuous recording of at least 7,200 seconds with both verified windows. A linked group can meet more than one requirement. Break ties by sorted stratum and seeded order within each stratum. Leave the seeded selections in place so the added recordings preserve the existing accent and silence coverage. This may increase the held-out count by up to three linked groups. Prior development exposures, prospective consent and processor approval still apply. Report any coverage that the admitted inventory cannot supply.

### Revision 8 · Evidence for the two-hour serving run

Before scoring serving latency, record the date, hardware, concurrency and cold-start state for each locked candidate. Bind the trial to the SHA-256 of a continuous frozen test recording at least 7,200 seconds long. Confirm permission for the measured processor. Measure from submitting the accepted job through a successfully saved transcript, including audio retrieval, decoding, recognition and post-processing. Record elapsed times when transcription, cleanup and saving begin and when the saved result is confirmed. A local replay with simulated dependencies contributes development evidence. The serving limit remains 30 minutes. [Measurement fields](../../eval/asr/README.md#measure-and-bind-the-upload-budget)

### Revision 9 · Qwen3 system-message glossary diagnostic

Before scoring, freeze the Qwen3-ASR 1.7B Q8_0 weights, audio projector and llama.cpp build in the asset manifest. Replay all 24 previously frozen authored glossary and foil recordings through the same CPU runtime and shared chunker. Send an empty system message for the plain arm. For the glossary arm send the instruction “Use these spellings only for terms that are spoken. Vocabulary:” followed by the supplied terms as a JSON list. Keep the audio in the user message, with identical zero-temperature settings in both arms. Report exact term recovery, unexpected matches on the foils, WER and wall time. This Qwen3 configuration is a development diagnostic. Word timings and serving measurements remain separate prerequisites. [Qwen3 context input](https://github.com/QwenLM/Qwen3-ASR/blob/main/qwen_asr/inference/qwen3_asr.py) · [Pinned local assets](../../eval/asr/llama-cpp.json)

For the timing follow-up, use those same 48 recognition results with the separately pinned Qwen3-ForcedAligner-0.6B on two CPU threads in FP32. Hold the recognized text fixed. Count a word as timed only when it matches the normalized recognized text in sequence and has a positive interval within an ordered, bounded timeline. Record zero-length intervals, clip-level text agreement and alignment latency for both arms. This measures estimated coverage. Absolute timing accuracy still requires independent reference anchors. [Pinned aligner assets](../../eval/asr/qwen3-forced-aligner.json)

### Revision 10 · Word timing on a technical lecture

Use the pinned two-hour NIST Handbook 133 Opus upload and its saved Parakeet development result. Take six 30-second clips in each of the first and last 15-minute windows, at 60, 210, 360, 510, 660 and 810 seconds into each window. Select words whose saved Parakeet intervals fit entirely inside each clip. Use that same text as the Qwen3-ForcedAligner input and the native Parakeet baseline. Decode the original upload without VAD for the fixed clips. Neither method receives publisher caption text.

Match normalized hypothesis words to caption words in sequence per clip. Use only matches whose cue is fully inside the clip. For each positive interval, count whether both ends fit inside the matching cue with a 250 ms allowance. Report matching and interval coverage, both rates on paired timed words, directional changes and alignment wall time. The allowance is defined at the caption cue scale. Publisher caption timing and authorship are unverified, and the native timing was used to select the input text. This trial is development evidence about cue agreement and alignment cost. The independent human word timing gate remains in force.

## Metrics and release gates

The local glossary diagnostic uses six authored technical passages and six topical foils. It renders every script with the same two eSpeak NG voice presets. Each passage contains all five supplied terms once and its foil contains none. Supply the same glossary to both scripts in the biased arm. Freeze the generated audio and inventory before decoding. Report exact term recall, extra term matches and raw WER for both arms. These synthetic recordings stay in development and use no hosted processors.

The local non-speech diagnostic fixes four conditions before recognition. Use five minutes each of shaped hiss, 50 Hz equipment hum, 60 Hz equipment hum and slowly varying ventilation-like noise. Generate ten distinct 30-second monophonic PCM clips per condition with seed `20261124`. Send every clip directly to the recognizer with an empty glossary and the shared VAD bypassed. Count normalized inserted words per condition and across all 20 minutes. These generated signals stay in local development. The release comparison keeps its independent verified silence or room-tone evidence and exact serving configuration requirements.

Normalize both references and hypotheses with Unicode NFKC, case folding, standardized apostrophes, punctuation stripping and whitespace collapse. Preserve digits and spoken filler words for WER. Report micro-WER (Levenshtein edit count divided by reference words), including the worst of the five required accent slices and the worst accented slice divided by the General American control. Bootstrap 2,000 draws with replacement at speaker/linked-group level within each slice (seed `20261124`, percentile 95% intervals). Report counts and interval endpoints. Score the raw ASR output before DeepSeek cleanup.

| Held-out measure | Release gate per candidate |
|---|---|
| Required accent coverage | At least 8 independent groups and 2,000 reference words per slice |
| WER without glossary | Every required slice ≤ 20%, with 95% upper endpoint ≤ 25%. Worst accented slice ≤ 2× General American, with both rates measured on the shared comparison. |
| Prospective WER without glossary | 20–30 lectures, at least 20 independent speakers, pooled WER ≤ 20%, 95% upper endpoint ≤ 25% |
| Glossary | At least 100 reference term occurrences, biased recall ≥ 85%, no reduction from the unbiased arm, and biased pooled WER at most 1 percentage point worse |
| Silence insertions | At most 0.5 inserted words per minute on at least 20 minutes of verified silence or non-speech room tone, submitted directly to the recognizer in a separate arm |
| Long recording drift | Compare timed hypotheses with verified references in matched first and last 15-minute windows. Late WER may be at most 5 percentage points higher. Require ≥95% word timestamp coverage overall and ≥95% of annotated anchors within 2 seconds. |
| Two-hour end-to-end runtime | At most 30 minutes on the serving configuration, including decoding and post-processing. Publish measured time, hardware, concurrency and whether the service was warm. |
| Cost and operations | Document measured billable inputs and dates, retention terms, tested fallback and capacity. Use the report to propose quotas and confirm budget before enabling. |

Use exact normalized whole-term matches for glossary recall, with matches capped at the reference occurrence count per term and recording. Also publish out-of-reference glossary matches. For abstentions and errors report missing predictions and refuse to pass an incomplete comparison. Select the two eligible models in lowest worst-slice WER order, breaking ties by prospective WER, cost per audio hour and candidate ID. The fallback needs a separate failure domain for the primary's ASR stage. Release requires two candidates that pass the frozen and prospective comparisons. No passing pair means uploads stay disabled.

## Cost model

Record ASR, ASR retries and failed billable attempts, glossary surcharges, LLM input/output/cache token counts, storage and egress separately. Use recurring prices in USD with dated sources, rounding and plan minimums. Show promotions as separate scenarios. Model self-hosted ASR as GPU USD/hour divided by (audio hours per active GPU hour × productive utilization), plus amortized billed cold starts. Add observed DeepSeek post-processing costs to both paths. Compute monthly totals at 1,000, 10,000 and 100,000 lecture-hours, with measured utilization and sensitivity bands. Calculate break-even from fixed and variable costs. M6 capacity is available off-peak hours × measured speed × measured headroom fraction, with overflow sent to Modal. Use conservative measured rates for quota proposals.

Publish `eval/reports/asr-v0/report.json`, `report.md` and `cost.md`. Include aggregate measurements, protocol revision, frozen inventory and configuration digests, provider platform limits, exclusions and explicit gate outcomes. The report may be refreshed as evidence is gathered. Label development measurements and missing evidence separately from held-out results.
