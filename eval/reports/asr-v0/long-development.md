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

## Two-hour NIST lecture on Parakeet

Parakeet TDT 0.6B v2 INT8 processed the first 7,200 seconds of the NIST Handbook 133 webinar in **404.01 seconds** on a Windows 11 Intel Core Ultra 7 258V. The cold run used two ONNX CPU threads at concurrency one and checked the Opus and weight hashes. The worker decoded 7,200.000 seconds and submitted 717 chunks. [NIST recording](https://www.nist.gov/video/overview-nist-handbook-133-checking-net-contents-packaged-goods) · [Aggregate run evidence](nist-handbook-133-parakeet-development.json) · [Reproduction](../../asr/README.md#nist-handbook-133-technical-lecture-review)

| Measure | Result |
| --- | ---: |
| Cold model initialization | 1.45 s |
| Upload verification | 9.53 s |
| Decode and recognize | 393.04 s |
| Normalized hypothesis words covered by timing | 14,273 / 14,375 (99.29%) |
| Final word end on source timeline | 7,199.680 s |

All retained intervals were bounded and ordered by start. The exact upload's first and last 15-minute windows contain 1,641 and 1,853 words in complete publisher cues. The two clips and boundary-crossing cues are staged for human review. The run measures local recognition without Storage, queues or post-processing, and incurred no hosted charges. Drift and word-boundary accuracy require verified references and human timing anchors.

The Silero development replay used the same Opus, Parakeet weights, ONNX ASR runtime and decoder. With 300 ms of trailing quiet, it submitted 1,637 chunks and completed in 417.95 seconds. All retained intervals were bounded and ordered by start. Timing covered 14,463 of 14,507 normalized hypothesis words (99.70%). The two hypotheses differ by 761 normalized edits. Verified reference windows are needed to establish which differences improve accuracy. [Paired run evidence](speech-detection-development.json) · [Silero reproduction](../../asr/README.md#compare-the-silero-speech-detector-locally)

The 600 ms Silero replay kept the same 300 ms pre-roll and all other settings. It submitted 651 chunks in 420.31 seconds, with bounded and ordered timing for 14,200 of 14,291 normalized words (99.36%). Comparing timed prediction words against the unverified publisher captions between the first and last complete cue boundaries yielded these development counts. [Exact run and cue bounds](speech-detection-development.json)

| Speech detection | Chunks | Local wall time | Early caption edits / words | Late caption edits / words |
| --- | ---: | ---: | ---: | ---: |
| WebRTC | 717 | 404.01 s | 103 / 1,641 | 149 / 1,853 |
| Silero, 300 ms pause | 1,637 | 417.95 s | 118 / 1,641 | 177 / 1,853 |
| Silero, 600 ms pause | 651 | 420.31 s | 85 / 1,641 | 165 / 1,853 |

An offline review packet includes the two exact 15-minute windows, the publisher's caption draft and 40 word prompts. The time fields begin blank. The packet contains no recognizer output, so a listener can correct the references and mark the actual timing independently. The review export binds labels to the same upload and converts clip-relative times to the full timeline. No human judgments have been submitted. [Listening and label export](../../asr/README.md#nist-handbook-133-technical-lecture-review)

### Word timing agreement with publisher cues

Twelve fixed 30-second clips from the first and last 15 minutes used the exact same Parakeet INT8 words for native timing and for Qwen3-ForcedAligner-0.6B. Of 657 words in complete publisher cues, 644 matched the Parakeet hypothesis in sequence. The comparison considers both endpoints inside the matching cue with a 250 ms allowance. [Protocol](../../../docs/rfcs/007-speech-recognition.md#revision-10--word-timing-on-a-technical-lecture) · [Aggregate evidence](nist-handbook-133-qwen-cue-development.json)

| Measure | Native Parakeet | Qwen3 alignment |
| --- | ---: | ---: |
| Positive timing intervals among the 644 caption matches | 630 | 611 |
| Within the publisher cue among the 611 words timed by both | 611 | 607 |

Qwen3 moved four paired intervals outside their cues and moved zero inside. It produced 26 zero-width intervals and retained the complete normalized hypothesis on seven clips. The saved native intervals determined which words were assigned to each clip. The original NIST publisher cues span several words and still need listening review. The comparison measures cue agreement, and independent word-boundary accuracy remains pending.

Both runs agreed on the decoded clips and measured counts. The second run finished after the test processes had stopped. On two Windows CPU threads in FP32, model initialization took 2.16 seconds and aligning the six minutes took 108.21 seconds. The run processed 3.33 seconds of audio per second of alignment and made zero hosted requests. [Run details](nist-handbook-133-qwen-cue-development.json)

FA-Bench reports 20 ms boundary F1 of 0.39 on both clean TIMIT and clean Buckeye for its Qwen3-ASR and Qwen3 forced alignment cascade. The same paper reports 50 ms boundary F1 of 0.82 on clean TIMIT and 0.84 on clean Buckeye when giving the aligner the reference transcript. Both use hand-marked boundaries. Nyra Labs reports a 39.4 ms mean absolute boundary error on its Buckeye setup when supplying reference text. The corpora and input protocols differ from this lecture replay. [FA-Bench paper and methods](https://arxiv.org/html/2609.32396v1#S3) · [Nyra Labs benchmark](https://nyra-labs.com/research/nyra-speech-timing-benchmark)

### Two-hour lecture worker replay

The lecture worker processed the exact NIST Opus upload in **394.512 seconds** on Windows 11 with an Intel Core Ultra 7 258V. Parakeet INT8 started cold with two ONNX CPU threads and one active job. The worker entered transcription at 9.945 seconds, cleanup at 394.320 seconds and saving at 394.492 seconds. It returned a validated encrypted result with 651 segments and 14,273 normalized timed words, matching the timed word count from the earlier direct run. [Aggregate replay evidence](nist-handbook-133-worker-replay.json)

The local run used HTTP doubles for Storage, the queue and DeepSeek. It built nine cleanup, summary and translation requests totaling 55,354 locally counted input tokens, and issued deletion after the simulated save. It made zero live provider requests. The measurements cover local worker execution. The 30-minute release gate requires a separate trial on the locked serving configuration. [Reproduction](../../asr/README.md#nist-handbook-133-technical-lecture-review) · [Serving evidence rule](../../../docs/rfcs/007-speech-recognition.md#revision-8--evidence-for-the-two-hour-serving-run)

## Upload preprocessing across Linux and M6

A two-CPU Linux x86-64 container with FFmpeg 5.1.9 and an Apple M6 with FFmpeg 9.0.2 read identical Ogg Opus files through the lecture worker's upload verifier and VAD. Both loaded `httpx` 0.28.1 and `webrtcvad-wheels` 2.0.14.post1 with identical worker audio and ASR adapter source hashes. The short files came from the app's WebCodecs and ffmpeg.wasm encoders in Chromium 159.0.8154.6, using the same AppTek development excerpt. [Prepared audio comparison](preprocessing-comparison.json)

| Upload | Verified duration on both hosts | Matching chunk boundaries | Identical chunk WAVs |
| --- | ---: | ---: | ---: |
| Two-hour oral argument | 7,200.000 s | 660 / 660 | 7 / 660 |
| WebCodecs lecture upload | 59.358 s | 7 / 7 | 4 / 7 |
| ffmpeg.wasm lecture upload | 59.340 s | 7 / 7 | 4 / 7 |

The two short inputs differed by one signed 16-bit PCM unit at about 0.5% of decoded samples across hosts. Disabling CPU-specific instruction paths with `-cpuflags 0` and enabling FFmpeg bit-exact flags still left differences, including when explicitly selecting `libopus` on both hosts. A repeat in the Linux container reproduced all input and chunk digests. On the two-hour recording, verifying and preparing chunks took 28.18 seconds in the Linux container and 10.81 seconds on M6. These are local preprocessing times. The test used zero provider requests and leaves recognition equivalence and measured off-peak capacity unverified. [Replay procedure](../../asr/README.md#compare-upload-preparation-across-hosts) · [FFmpeg decoder documentation](https://ffmpeg.org/ffmpeg-codecs.html#libopus)

## Fixed-point Opus builds

Independent builds used the same signed FFmpeg 9.0.2 sources and pinned Opus 1.6.1 sources. The native Opus control with matching FFmpeg source and compiler flags reproduced 659 of the 660 long-recording chunk WAVs. The fixed-point libopus builds produced identical decoded PCM and byte-identical WAVs for all 673 chunks across the same three uploads. They also matched all seven chunks from the original 16-bit PCM WAV used for the browser excerpts. On M6 the worker verified and chunked the two-hour recording in 6.90 seconds. The Linux capture shared its host with concurrent verification and took 109.30 seconds for those two steps. These observations cover preprocessing. [Aggregate comparisons and binary hashes](fixed-point-preprocessing.json) · [Fixed-point Opus build instructions](https://github.com/xiph/opus/tree/v1.6.1)

The two recognizer snapshots for Scribe v3 and AssemblyAI STT-3.7 were captured on Linux and passed the worker's installed-runtime check on M6 with the fixed-point build. The stock M6 FFmpeg failed the same check. The fixed-point build changed the VAD chunk count on two of the three uploads against the earlier development path. Its accuracy and operating evidence still needs the frozen evaluation on the matched deployment path. The builds and replay made zero provider requests. [Build and replay instructions](../../asr/README.md#build-the-same-hosted-asr-decoder-on-linux-and-m6)

### Recognition with the fixed-point build

A local CPU run used Parakeet TDT 0.6B v2 INT8 with two intra-op threads and the worker's VAD. Each of the five AppTek WAVs was encoded once to mono Opus. Stock FFmpeg 5.1.9 and fixed-point FFmpeg 9.0.2 each verified and decoded the same checksummed uploads before recognition. WER uses the publisher's reference words. Each accent has one development recording. [Pinned AppTek release](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues/tree/82a72903da3c868604f6dc20ddc8788b25ed4f86) · [Reproduction](../../asr/README.md#compare-recognition-with-stock-and-fixed-point-opus)

| AppTek measure | Stock | Fixed-point |
| --- | ---: | ---: |
| Word errors / 473 reference words | 156 | 147 |
| Pooled WER | 32.98% | 31.08% |
| 95% group bootstrap interval | 21.85–47.42% | 21.88–45.62% |
| VAD chunks | 71 | 74 |

The two sets of hypotheses differed by 44 normalized word edits. The Chinese excerpt accounted for 22 edits and 10 fewer errors. The Indian excerpt had two more errors and the Southern US excerpt had one fewer. Error counts stayed equal for the other two excerpts. These five groups give a small development comparison.

The continuous recording used the same exact Opus input and model weights as the archived stock run. The archived configuration omits the decoder version. The original experiment recorded it in this report. The fixed-point container had a two-CPU limit and shared the host. The stock run used a four-CPU limit. The reported times reflect both the decoder and these differences in available CPU capacity.

| Two-hour measure | Archived stock | Fixed-point |
| --- | ---: | ---: |
| Verified audio duration | 7,200.000 s | 7,200.000 s |
| VAD chunks | 660 | 658 |
| Timed normalized words / hypothesis words | 20,853 / 20,853 | 20,849 / 20,849 |
| Observed local wall time | 373.99 s | 871.21 s |

The hypotheses differed by 303 normalized edits, equivalent to 1.45% of the archived run's word count. Among the 20,669 lexically aligned timed tokens, the 95th percentile absolute shifts were 40 ms for starts and 60 ms for ends. Four aligned starts moved by more than 2 seconds. The maximum start and end shifts were 2.20 and 2.40 seconds. Both sets of starts were monotonic and every timed interval was inside the verified upload duration.

Absolute accuracy and drift still require independently checked reference windows and time anchors. The evaluated recognizer and both corpora are development evidence. The local trials made zero hosted requests. [Aggregate measurements and fingerprints](fixed-point-recognition.json)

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
