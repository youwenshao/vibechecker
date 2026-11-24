# Narration evaluation · tts-v0

**Release eligibility is closed.** Seven configurations completed development and four completed held-out synthesis. Student preference, human timing labels, the locked Phase 3 recognizer and recurring workload costs are pending. Production voice and quota remain unset. [RFC-008 protocol](../../../docs/rfcs/008-narrated-study-videos.md) · [Candidate status and frozen shortlist](candidates.md)

The [frozen English script bank](../../tts/README.md) contains 12 development and 12 held-out scripts with accepted technical-term and number spellings.

## Held-out synthesis and review preparation · 24 November 2026

All 48 first attempts completed. Each of the four frozen configurations produced renderer-valid captions for its 12 scripts and ordered estimates for all 48 caption anchors. Timing accuracy requires comparison with independent human labels. The comparison digest is `10b970a4eebb14aa5d6ccd141ba05ea53ade4e66023d03bd686f8e5d5f0e436a`. [Verified synthesis aggregate](report.json) · [Held-out procedure](../../tts/README.md#held-out-synthesis-and-review)

| Configuration | Narrated audio | Median synthesis | p95 synthesis | Synthesis seconds per narrated minute | Credits in responses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Eleven v4 | 104.480 s | 2.453 s | 3.603 s | 17.47 | 592 |
| Eleven v4 Turbo | 105.430 s | 1.481 s | 1.733 s | 10.31 | Unavailable |
| Eleven Flash v2.5 | 97.526 s | 0.466 s | 0.860 s | 3.79 | 298 |
| Kokoro INT8 | 101.373 s | 1.894 s | 2.333 s | 13.22 | Local CPU |

The hosted arms submitted 1,482 authored characters each at concurrency one, using included credits with overages disabled. The responses provided no exact hosted model revision. Median time to first audio on Turbo was 0.604 s. Kokoro ran offline with the pinned two-thread serving runtime and a two-CPU container cap. Synthesis times cover first attempts through caption processing. The p95 is the maximum of 12 observations. Worker time and recurring cost per rendered video minute still need measurement. [Cost model](cost.md)

Six blinded forms cover 72 script and candidate-pair combinations, with six appearances in each A/B position per matchup. The annotator kit holds 48 opaque WAVs and their anchor prompts. Every reviewer copy matched its normalized master. Chromium loaded all 144 listening WAV entries offline and exported a temporary test CSV. The study has received zero student ratings and zero human timing judgments. [Review kits and scoring](../../tts/README.md#held-out-synthesis-and-review)

A routing check used the frozen form and task map to verify that one completed form from each of six distinct listeners covers all 12 scripts and gives six listener codes in every matchup. Local concurrent render trials also verified all four held-out audio configurations through signed MP4 export. The cost report records wall time, overlapping attempts and the current dispatch ceiling. [Concurrent render evidence](cost.md#concurrent-local-render-workers)

Six offline ZIPs contain listening forms and audio verified against the frozen task map and normalized audio. Scoring from the roster accepted all 72 browser-generated test rows and excluded one listener's 12 rows after withdrawing their test enrollment. The real roster is empty. [Roster and packet workflow](../../tts/README.md#held-out-synthesis-and-review)

The caption review page covers all 192 frozen prompts and plays the 48 checksum-verified WAVs with opaque clip IDs. Chromium played every file offline and exported a test CSV with an interval and an explicit absence. The scorer recorded those two decisions and left 190 prompts unreviewed. The caption test used temporary data. Human timing submissions are still pending. [Caption review workflow](../../tts/README.md#held-out-caption-anchors)

## Development comparison · 24 November 2026

We synthesized each of the 12 original English development scripts per configuration. We ran the loudness-normalized 24 kHz mono audio through provisional CPU Parakeet TDT 0.6B v2 INT8 and scored exact normalized phrase matches against the frozen spelling alternatives. The numeric targets are a subset of the technical terms. These counts combine recognition and narration errors. [Scoring and reproduction](../../tts/README.md)

| Configuration | Scored scripts | Terms recovered | Numbers recovered | Median full request | p95 full request | Wall seconds per narrated minute |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Eleven v4 | 12/12 | 51/53 | 10/10 | 2.970 s | 4.361 s | 21.10 |
| Eleven v4 Turbo, synchronized alignment | 12/12 | 51/53 | 10/10 | 1.443 s | 1.799 s | 9.93 |
| Eleven Flash v2.5 | 12/12 | 52/53 | 10/10 | 0.481 s | 0.880 s | 3.82 |
| Kokoro-82M INT8 | 12/12 | 52/53 | 10/10 | 2.734 s | 3.213 s | 19.14 |
| Magpie TTS F16 | 12/12 | 49/53 | 10/10 | 24.954 s | 26.804 s | 161.25 |
| Qwen3-TTS 1.7B Q8_0, Ryan | 12/12 | 47/53 | 9/10 | 46.419 s | 74.365 s | 320.65 |
| VoxCPM2 Q8_0, original narrator | 12/12 | 51/53 | 9/10 | 91.763 s | 112.686 s | 671.28 |

Each configuration processed one script at a time. The p95 is the nearest-rank observation, which is the maximum at this sample size. Turbo returned first audio in a median 0.592 seconds. Kokoro loaded once before its timed calls. Magpie, Qwen3 and VoxCPM2 included model load in each call. Qwen3 and VoxCPM2 overlapped in separate four-CPU containers on the same host and loaded weights from Windows-mounted paths. The timings cover synthesis on the short scripts under those observed conditions. [Aggregate data](report.json) · [Cost and scope](cost.md)

All three ElevenLabs configurations passed the caption parser and aligned all 1,214 alphanumeric source characters across 12 scripts. The unsynchronized Turbo diagnostic returned 12 audio responses with zero native alignment frames. The synchronized run used the provider's alignment option and joined chunk-relative timings. Kokoro supplied 1,685 positive-duration phoneme timings and a zero-duration punctuation marker at the end of each script. The Magpie, Qwen3 and VoxCPM2 CLIs returned audio without native timings and need separate caption alignment. [Voice provenance](voices.md) · [Turbo synchronization](https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/realtime-tdd) · [Timing measurement](../../tts/README.md#held-out-caption-anchors)

A local development replay verified the new preparation workflow with 12 Kokoro worker outputs and 12 archived Eleven v4 samples. Each model yielded 40 valid native intervals for the development phrases. The runner checked the normalized audio hashes and built one blind form with 12 comparisons. The study still needs consented ratings and independent timing labels. This replay used the local CPU and incurred no provider charges. [Held-out workflow and commands](../../tts/README.md#held-out-synthesis-and-review)

The round-trip runner verified that same set of 24 normalized WAVs and the runtime fingerprint before opening provisional Parakeet INT8. It recovered 51 of 53 technical terms from Eleven v4 and 52 from Kokoro. Both recovered all 10 numeric targets. One network-isolated ASR evaluation also verified the same configuration and recorded its fingerprint in the candidate scorecard. The narration result belongs to the development split. [Round-trip aggregate](round-trip-development.json)

## Offline forced alignment

Each arm used the same 12 development clips per candidate and 40 named phrases. The wav2vec 2.0 aligner tested forced timing alone, recovery from exact words in its own decoded output, and additional recovery from Parakeet TDT v2 word timings. Recovery required exact matches and ordered intervals within neighboring word bounds.

| Narration | Complete scripts out of 12, forced / greedy / Parakeet | Timed anchors out of 40, forced / greedy / Parakeet | Parakeet-assisted median alignment time |
| --- | ---: | ---: | ---: |
| Magpie | 5 / 6 / 8 | 30 / 31 / 35 | 1.56 s |
| Qwen3 | 5 / 5 / 7 | 34 / 34 / 37 | 1.64 s |
| VoxCPM2 | 7 / 7 / 8 | 33 / 33 / 37 | 1.49 s |
| Eleven v4 reference clips | 6 / 7 / 9 | 32 / 33 / 38 | 1.64 s |

All three methods rejected digital silence, 48 wrong-script controls, and 48 absent-phrase controls. On the 38 paired Eleven v4 intervals from the Parakeet-assisted run, median absolute start and end discrepancies from native timing were 42 ms and 58 ms. The nearest-rank p95 discrepancies were 198 ms and 158 ms. Independent human timing is pending. The network-isolated Linux runs used two CPUs and one clip at a time. Latency includes decoding and alignment. The Parakeet-assisted run took 8.19 seconds to load both models and incurred no hosted charges. Its incomplete caption coverage keeps the aligner in development. [Matched measurements](forced-alignment-development.json) · [Reproduction](../../tts/README.md#offline-forced-alignment-test)

A second matched comparison used the same 48 audio hashes and FFmpeg 5.1.9 for all three arms. Retaining whole timed recognizer groups left coverage at 34 of 48 complete tracks and 148 of 160 anchors. An audit traced 12 of 19 missing words to exact Parakeet intervals that overlapped a neighboring interval. Trimming at most 80 ms from an eligible interval recovered eight missing word timings. Complete tracks rose to 38 of 48 and anchor coverage to 149 of 160. Qwen3 and VoxCPM2 gained two complete tracks each. [Caption recovery comparison](caption-recovery-development.json)

All three arms rejected digital silence and all 96 mismatch controls. The Eleven v4 p95 differences from native timing remained 198 ms at the start and 158 ms at the end. The earlier FFmpeg 7.0.2 run and this run had different baseline coverage, so the comparison uses the fresh matched baseline. The replay used archived audio and zero hosted requests. Eleven missing words, incomplete tracks and pending human timing keep the aligner in development. [Reproduction](../../tts/README.md#offline-forced-alignment-test)

## Blind listening

Twenty-one offline forms cover all 252 development script and candidate-pair combinations once, with balanced A/B presentation and opaque filenames. The scorer reports paired aggregate preferences and clarity with uncertainty by participant and script. Chromium decoded both new candidates' playback files, and local CSV export and ingestion passed with test entries. Student responses are pending. [Evaluation procedure](../../tts/README.md)

Two short eSpeak NG readings with scene-level cues verified the local composition path. That voice is a development fixture outside the candidate pool. [Render evidence](../../../docs/plans/phase-4-evidence.md)

## Local Kokoro caption and render check

The pinned two-thread Kokoro worker regenerated the 12 English development scripts and produced 35 readable, nonoverlapping cues. The caption text matched across all 12 saved and regenerated clips. Eleven clip timelines matched exactly. The largest observed differences were 21 ms at a cue start and 22 ms at a cue end. The regenerated WAVs had different hashes than the earlier development WAVs. Held-out listeners and human timing labels need audio from this exact serving configuration. [Aggregate timing checks](kokoro-caption-development.json)

A network-isolated worker processed a two-scene English storyboard end to end with Kokoro and local HTTP doubles. It rendered 365 frames at 1080 × 1920, with timed captions and the AI-narrated label. The C2PA SDK verified the signature and media hash with a test certificate. Model loading, captioning and rendering used no hosted narration. [Phase 4 worker evidence](../../../docs/plans/phase-4-evidence.md)

## Cantonese serving development check

Eleven v4 with the premade George voice accepted `yue` on the normal dialogue endpoint for all three authored scenes. The 116 characters used 46 included credits with usage extension disabled. The final offline replay completed the five worker stages in 30.31 seconds and produced a signed 30.534-second 1080 × 1920 MP4. The private test trust anchor validated the export. [Vendor model and language codes](https://elevenlabs.io/docs/overview/models#eleven-v4) · [Reproduction](../../tts/README.md#cantonese-serving-development-check)

Using the same MP3s and timing responses, the caption parser reduced the longest cue from 54 to 40 display columns. It preferred pause punctuation at clause breaks and kept trailing punctuation with its text. All 116 characters appeared in nine timed cues. Frame checks sampled the midpoint of every cue and confirmed readable glyphs inside the frame. All 36 archived English caption tracks remained identical. Pronunciation and timing accuracy still need independent human review. [Aggregate check](cantonese-development.json)

## Earlier technical probes · 24 November 2026

One original 114-character English script was submitted once per model in the existing ElevenLabs account. The voice endpoint classified George as premade. No prospective lecture material was used.

| Configuration | Exact character alignment | Final character time | Client wall time | Response credits |
| --- | --- | ---: | ---: | ---: |
| Eleven v4, REST dialogue with timestamps | 114 / 114 | 8.000 s | 4.095 s | 46 |
| Flash v2.5, REST speech with timestamps | 114 / 114 | 7.662 s | 0.570 s | 23 |

The account had included credits and usage extension was disabled. Each row records one observation of whole-request latency and coverage. [Voice models](https://elevenlabs.io/docs/overview/models) · [Dialogue with timing](https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps) · [Speech with timing](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps)
