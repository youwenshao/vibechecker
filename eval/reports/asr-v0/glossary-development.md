# Local paired glossary diagnostic

Whisper large-v3 INT8, Granite Speech 5.0 2B Q8_0, SOV-Transcribe-1 4-bit and Qwen3-ASR 1.7B Q8_0 each decoded 24 synthetic clips twice, with the glossary off and on. Six technical passages and six topical foils were rendered with the same two eSpeak NG voice presets. The clips contain 510 reference words and 60 exact term occurrences. Each foil receives its paired passage's five-term glossary. [Frozen diagnostic procedure](../../asr/README.md#local-glossary-diagnostic)

| Candidate | Exact terms recalled off / on | Word error rate off / on | Extra term matches off / on |
| --- | ---: | ---: | ---: |
| Whisper large-v3 INT8 | 40 / 60 → 57 / 60 | 6.27% → 1.76% | 0 / 0 |
| Granite Speech 5.0 2B Q8_0 | 37 / 60 → 53 / 60 | 8.24% → 2.94% | 0 / 0 |
| SOV-Transcribe-1 4-bit | 46 / 60 → 60 / 60 | 5.29% → 0.59% | 0 / 0 |
| Qwen3-ASR 1.7B Q8_0, system context | 40 / 60 → 60 / 60 | 8.63% → 1.18% | 0 / 0 |

Each candidate returned 48 observations. No supplied terms appeared in the foil predictions. SOV used M6 Metal and processed 449.12 audio seconds across both arms in 55.32 seconds including model setup. Whisper, Granite and Qwen3 ran in network-isolated CPU containers. The runs incurred no hosted charges. [Aggregate results and digests](glossary-development.json) · [SOV runtime measurements](sov-mlx-development.json)

Qwen3 used the same chat endpoint and audio bytes in both arms. The glossary arm put the supplied list in the system message. It took 114.14 seconds for the plain arm and 124.34 seconds for the glossary arm after 10.08 seconds of startup. These responses contained text. [Protocol and input format](../../../docs/rfcs/007-speech-recognition.md#revision-9--qwen3-system-message-glossary-diagnostic)

Qwen3-ForcedAligner-0.6B processed all 48 saved transcripts locally on two Windows CPU threads in FP32. Positive intervals matched 489 of 512 normalized words in the plain arm (95.51%) and 504 of 510 in the glossary arm (98.82%). All 48 timelines were ordered and bounded. Alignment took 67.58 seconds for the plain arm and 71.32 seconds for the glossary arm after 1.96 seconds of setup. These are estimated intervals. Independent anchor accuracy and a measured serving run are still pending. [Alignment pins](../../asr/qwen3-forced-aligner.json) · [Aggregate coverage and latency](glossary-development.json)

A follow-up held the recognizer words fixed and measured cue agreement on twelve technical lecture clips. [NIST cue comparison](long-development.md#word-timing-agreement-with-publisher-cues)

The two scripted voice presets provide a functional check of both glossary paths. The release gate requires at least 100 term occurrences in its eligible held-out audio. The enforced report rejected release for this inventory. [RFC 007](../../../docs/rfcs/007-speech-recognition.md#metrics-and-release-gates)
