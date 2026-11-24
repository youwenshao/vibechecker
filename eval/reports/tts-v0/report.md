# Narration evaluation · tts-v0

**Release eligibility is closed.** Seven of the eleven configurations completed the development comparison. Held-out synthesis, student preference, human timing labels and the locked Phase 3 recognizer are pending. Production voice and quota remain unset. [RFC-008 protocol](../../../docs/rfcs/008-narrated-study-videos.md) · [All candidate configurations and access](candidates.md)

The [frozen English script bank](../../tts/README.md) contains 12 development and 12 held-out scripts with accepted technical-term and number spellings.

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

All three ElevenLabs configurations passed the caption parser and aligned all 1,214 alphanumeric source characters across 12 scripts. The unsynchronized Turbo diagnostic returned 12 audio responses with zero native alignment frames. The synchronized run used the provider's alignment option and joined chunk-relative timings. Kokoro supplied 1,685 positive-duration phoneme timings and a zero-duration punctuation marker at the end of each script. The Magpie, Qwen3 and VoxCPM2 CLIs returned audio without native timings and need separate caption alignment. The held-out timing benchmark has 48 frozen phrases across 12 scripts. Human labels and held-out synthesis remain pending. [Voice provenance](voices.md) · [Turbo synchronization](https://elevenlabs.io/docs/eleven-api/guides/how-to/websockets/realtime-tdd) · [Timing measurement](../../tts/README.md#held-out-caption-anchors)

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

## Blind listening

Twenty-one offline forms cover all 252 development script and candidate-pair combinations once, with balanced A/B presentation and opaque filenames. The scorer reports paired aggregate preferences and clarity with uncertainty by participant and script. Chromium decoded both new candidates' playback files, and local CSV export and ingestion passed with test entries. Student responses are pending. [Evaluation procedure](../../tts/README.md)

Two short eSpeak NG readings with scene-level cues verified the local composition path. That voice is a development fixture outside the candidate pool. [Render evidence](../../../docs/plans/phase-4-evidence.md)

## Local Kokoro caption and render check

The pinned two-thread Kokoro worker regenerated the 12 English development scripts and produced 35 readable, nonoverlapping cues. The caption text matched across all 12 saved and regenerated clips. Eleven clip timelines matched exactly. The largest observed differences were 21 ms at a cue start and 22 ms at a cue end. The regenerated WAVs had different hashes than the earlier development WAVs. Held-out listeners and human timing labels need audio from this exact serving configuration. [Aggregate timing checks](kokoro-caption-development.json)

A network-isolated worker processed a two-scene English storyboard end to end with Kokoro and local HTTP doubles. It rendered 365 frames at 1080 × 1920, with timed captions and the AI-narrated label. The C2PA SDK verified the signature and media hash with a test certificate. Model loading, captioning and rendering used no hosted narration. [Phase 4 worker evidence](../../../docs/plans/phase-4-evidence.md)

## Earlier technical probes · 24 November 2026

One original 114-character English script was submitted once per model in the existing ElevenLabs account. The voice endpoint classified George as premade. No prospective lecture material was used.

| Configuration | Exact character alignment | Final character time | Client wall time | Response credits |
| --- | --- | ---: | ---: | ---: |
| Eleven v4, REST dialogue with timestamps | 114 / 114 | 8.000 s | 4.095 s | 46 |
| Flash v2.5, REST speech with timestamps | 114 / 114 | 7.662 s | 0.570 s | 23 |

The account had included credits and usage extension was disabled. Each row records one observation of whole-request latency and coverage. [Voice models](https://elevenlabs.io/docs/overview/models) · [Dialogue with timing](https://elevenlabs.io/docs/api-reference/text-to-dialogue/convert-with-timestamps) · [Speech with timing](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps)
