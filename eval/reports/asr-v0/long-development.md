# ASR v0 · Long-recording development diagnostics

Measured on 24 November 2026 with Parakeet TDT 0.6B v2 INT8 on an Intel Core Ultra 7 258V, in a Linux container capped at four CPUs. ONNX Runtime 1.32.0 used two intra-op threads at concurrency one. ONNX ASR was 0.12.0. FFmpeg 5.1.9 decoded with the lecture worker's WebRTC VAD and 30-second chunk cap. Both the downloaded source and local input are checksummed. No sample was sent to a hosted provider. [Reproduction](../../asr/README.md) · [Pinned weights](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx/tree/0bbb45a3365852604aef28b538a8f066f4ccaa85)

## Two hours of continuous speech

The first 7,200 seconds of the official 149-minute oral argument for docket 24-656 were encoded as 24 kbps mono Opus, 22,041,802 bytes on disk. The worker's verifier decoded exactly 7,200.000 seconds. The trial used the public recording to exercise the upload and ASR path over a continuous timeline. It excludes Storage, queues and DeepSeek post-processing. [Recording and download](https://www.supremecourt.gov/oral_arguments/audio/2024/24-656)

| Measure | Result |
| --- | ---: |
| Cold model initialization | 3.29 s |
| Upload verification | 9.45 s |
| Decode and recognize | 361.26 s |
| Total observed local wall time | 373.99 s |
| Chunks submitted | 660 |
| Normalized hypothesis words with timing | 20,853 / 20,853 |
| Final word end on source timeline | 7,199.400 s |

Word starts were monotonic and intervals stayed inside the verified audio duration. The measured timing coverage uses first-token starts. Inferred word ends extend through the final token's encoder frame. Temporal accuracy and drift require independent human anchors and reference windows. [ONNX ASR timestamp API](https://github.com/istupakov/onnx-asr/blob/v0.12.0/docs/usage.md#timestamps-and-log-probabilities)

## The same two hours on Whisper large-v3 Metal

The pinned FP16 MLX checkpoint processed the same Opus bytes on an Apple M6 with 32 GiB of unified memory and FFmpeg 9.0.2. A fresh process loaded the model in its first recognition call. One job ran at a time. [Configuration and reproduction](../../asr/README.md#whisper-large-v3-on-apple-metal) · [Aggregate measurements](whisper-mlx-development.json)

| Measure | Result |
| --- | ---: |
| MLX runtime setup | 0.53 s |
| Opus verification | 5.24 s |
| Decode and recognize, including model load | 887.19 s |
| Total observed local wall time | 892.99 s |
| Chunks submitted | 660 |
| Normalized hypothesis words with timing | 20,896 / 20,995 (99.53%) |

Word starts were monotonic and every retained interval stayed inside the verified audio duration. This run measures local recognition and timing coverage. Human anchors, drift, Storage, queue and DeepSeek timing still need separate evidence. The run incurred zero hosted charges.

## Earnings21 development accuracy

The longest recording in the pinned release is 95 minutes 40.608 seconds. Initializing the model, decoding and recognizing its PCM WAV took 294.94 seconds across 1,070 chunks. The comparison used the published human transcript's token column and the RFC-007 word normalization. The publisher's scoring tool allows additional equivalences, so benchmark leaderboard scores use a different protocol. [Earnings21 data and scoring](https://github.com/revdotcom/speech-datasets/blob/main/earnings21/README.md) · [Human transcription method](https://www.isca-archive.org/interspeech_2021/delrio21_interspeech.pdf)

| Measure | Result |
| --- | ---: |
| Reference words | 14,742 |
| Substitutions | 990 |
| Deletions | 1,132 |
| Insertions | 511 |
| Full-recording word error rate | 17.86% |
| Normalized hypothesis words with timing | 14,033 / 14,121 (99.38%) |

The reference includes no token times. Matching its transcript to each 15-minute window and measuring timing accuracy require independent labels. This recording is one development observation.

## Digital silence control

Parakeet returned zero words across forty 30-second chunks of 16 kHz mono digital silence. The run bypassed VAD so all 20 minutes reached recognition. This test covers an all-zero input. Nonzero room tone and the frozen release cohort remain pending. [Aggregate measurements and digests](long-development.json)
