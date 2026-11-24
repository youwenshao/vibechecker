# Local paired glossary diagnostic

Whisper large-v3 INT8, Granite Speech 5.0 2B Q8_0 and SOV-Transcribe-1 4-bit each decoded 24 synthetic clips twice, with the glossary off and on. Six technical passages and six topical foils were rendered with the same two eSpeak NG voice presets. The clips contain 510 reference words and 60 exact term occurrences. Each foil receives its paired passage's five-term glossary. [Frozen diagnostic procedure](../../asr/README.md#local-glossary-diagnostic)

| Candidate | Exact terms recalled off / on | Word error rate off / on | Extra term matches off / on |
| --- | ---: | ---: | ---: |
| Whisper large-v3 INT8 | 40 / 60 → 57 / 60 | 6.27% → 1.76% | 0 / 0 |
| Granite Speech 5.0 2B Q8_0 | 37 / 60 → 53 / 60 | 8.24% → 2.94% | 0 / 0 |
| SOV-Transcribe-1 4-bit | 46 / 60 → 60 / 60 | 5.29% → 0.59% | 0 / 0 |

Each candidate returned 48 observations. No supplied terms appeared in the foil predictions. SOV used M6 Metal and processed 449.12 audio seconds across both arms in 55.32 seconds including model setup. Whisper and Granite ran in network-isolated CPU containers. The runs incurred no hosted charges. [Aggregate results and digests](glossary-development.json) · [SOV runtime measurements](sov-mlx-development.json)

The two scripted voice presets provide a functional check of both glossary paths. The release gate requires at least 100 term occurrences in its eligible held-out audio. The enforced report rejected release for this inventory. [RFC 007](../../../docs/rfcs/007-speech-recognition.md#metrics-and-release-gates)
