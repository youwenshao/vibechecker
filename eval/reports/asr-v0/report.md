# ASR v0 · Lecture transcription

Release gate pending. RFC 007 requires two passing models in independent failure domains.

| Candidate | Dev WER | Worst held-out slice WER | Prospective WER | Gates |
|---|---:|---:|---:|---|
| scribe-v3 | — | — | — | Pending measurement |
| assemblyai-stt-3.7 | — | — | — | Pending measurement |
| gemini-3.5-transcribe | — | — | — | Offline adapter verified. Live measurement pending. |
| soniox-async-v6 | — | — | — | Pending measurement |
| nova-3 | — | — | — | Pending measurement |
| speechmatics-enhanced | — | — | — | Offline adapter verified. Live measurement and model revision pending. |
| azure-llm-speech-202609 | — | — | — | Offline adapter verified. Resource region, September build and live measurement pending. |
| deepseek-asr | — | — | — | Pending measurement |
| nemotron-3.5-transcribe | — | — | — | Metal headroom was insufficient. The CPU preflight hit its memory limit. |
| qwen3-asr-1.7b | 21.78% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| granite-speech-5.0-2b | 39.96% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| cohere-transcribe-03-2026 | 32.98% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| canary-qwen-2.5b | 26.43% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| parakeet-tdt-0.6b-v2 | 27.27% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| sov-transcribe-1 | 22.83% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| whisper-large-v3 | 30.23% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |

Nova-3 now has a version-checked adapter in the evaluation runner and lecture worker. The public catalog confirmed the pinned English batch revision. Fixtures exercised both glossary arms and native word timings. The account credential could read its project and received HTTP 403 when checking credits, so the adapter has no live recognition measurements. [Configuration and reproduction](../../asr/README.md#deepgram-nova-3)

Gemini 3.5 Transcribe's offline checks covered inline audio, stateless requests, native word times in the plain arm and custom vocabulary in the glossary arm. The fixed-point Linux decoder and evaluator processed one synthetic recording through two mock calls in each arm. The provider documents that vocabulary bias and word timing cannot be requested together. The evaluator limits this profile to development. No key was configured in the workstation environment or either local repository, and no audio was sent to Google. [Configuration and reproduction](../../asr/README.md#gemini-35-transcribe) · [Model limitations](https://aistudio.google.com/docs/models/gemini-3.5-transcribe#feature-support-and-limitations)

The Soniox project catalog returned `stt-async-v6` on 24 November 2026. The project key received HTTP 403 when reading the organization balance. The evaluator used local fixtures to verify glossary requests, token timing, and deletion of both resources. No audio was uploaded to Soniox. [Configuration and reproduction](../../asr/README.md#soniox-async-v6)

The Speechmatics key returned HTTP 200 for the EU1 job list and usage statistics. The usage reply contains no remaining credit balance. An offline run used the evaluator and fixed-point Linux decoder on an AppTek development clip with mocked processor permission and API responses. It ran both arms across 11 decoded chunks each and confirmed all 22 fixture deletions. Separate fixtures exercised timed words, filler preservation, a model mismatch, failed deletion and recovery after a lost create response. The adapter made zero live audio submissions. The Enhanced build revision remains unreported. [Evaluation procedure](../../asr/README.md#speechmatics-enhanced) · [Usage fields](https://docs.speechmatics.com/api-ref/batch/get-usage-statistics)

The Azure development adapter ran both glossary arms through the evaluator and fixed-point Linux decoder on the same AppTek clip. A network-isolated test double received 11 enhanced requests per arm and returned word offsets that the evaluator mapped to the recording timeline. Microsoft publishes both July and September release labels across views of its service-managed model documentation. The regional resource is unconfigured, and there is no verified returned build revision or free allocation. This trial sent zero live requests. [Evaluation procedure](../../asr/README.md#azure-llm-speech) · [General model documentation](https://learn.microsoft.com/azure/ai-services/speech-service/llm-speech) · [September model documentation](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/llm-speech?pivots=programming-language-python&tabs=new-foundry%2Clinux%2Cwindows)

## Development WER by accent

| Candidate | Chinese | Indian | Scottish | Southern US | General American |
|---|---:|---:|---:|---:|---:|
| qwen3-asr-1.7b | 11.70% | 19.15% | 27.03% | 16.81% | 40.98% |
| cohere-transcribe-03-2026 | 23.40% | 12.77% | 28.83% | 30.97% | 90.16% |
| canary-qwen-2.5b | 23.40% | 13.83% | 25.23% | 23.89% | 57.38% |
| granite-speech-5.0-2b | 41.49% | 15.96% | 24.32% | 32.74% | 116.39% |
| parakeet-tdt-0.6b-v2 | 22.34% | 13.83% | 30.63% | 32.74% | 39.34% |
| sov-transcribe-1 | 18.09% | 10.64% | 25.23% | 28.32% | 34.43% |
| whisper-large-v3 | 24.47% | 14.89% | 17.12% | 26.55% | 93.44% |

The JSON report includes observation counts and gate outcomes. Confidence intervals require at least two independent groups in a comparison.

## Granite and Qwen3 local CPU measurements · 24 November 2026

Both models processed the same five frozen AppTek development clips and 473 reference words as the Parakeet and Whisper runs above. The new runs used llama.cpp b12651 in a network-isolated Linux container on an Intel Core Ultra 7 258V. Each used four CPU threads and one slot. Both models used Q8_0 text weights. Granite used its publisher's F16 projector and Qwen3 used a Q8_0 projector. [Pinned configuration and reproduction](../../asr/README.md#local-granite-and-qwen3-comparison)

| Configuration | WER | 95% pooled interval | Recognition wall time | Local server startup |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-ASR 1.7B Q8_0 | 21.78% | 15.35–29.92% | 97.53 s | 16.62 s |
| Granite Speech 5.0 2B Q8_0 | 39.96% | 23.14–71.91% | 157.01 s | 15.11 s |

Recognition time covers audio decoding and chunking after server startup. No vendor charges were incurred. These runs collected text only. Granite supports keyword prompts. A term-recall comparison still requires an annotated glossary. The General American excerpt is a single clip with 61 reference words and 28 submitted speech chunks. Insertions accounted for 57 of Granite's 71 errors there. Per-accent confidence intervals require additional independent groups. The release decision still requires the frozen and prospective comparisons and two passing failure domains.

### General American development excerpt replay

The 60-second crop and its 61-word reference both reproduce exactly from the pinned AppTek source. The worker sent 28 chunks, of which 22 totaling 20.02 seconds fell entirely outside the five annotated speech spans. Across all 41.34 seconds outside those spans, zero of 2,067 20 ms frames exceeded −40 dBFS RMS. [Pinned source metadata](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues/blob/82a72903da3c868604f6dc20ddc8788b25ed4f86/diarization/en-US_General/metadata.jsonl) · [Replay evidence](apptek-general-chunk-development.json)

| Local model | Full replay WER | Words in chunks outside the speech spans | WER with those chunk outputs omitted |
| --- | ---: | ---: | ---: |
| Parakeet INT8 | 39.34% | 14 | 16.39% |
| Cohere Transcribe INT8 | 90.16% | 45 | 16.39% |

The full replays reproduced both archived normalized predictions. The diagnostic omits outputs using the publisher's speech spans, which the worker does not receive. The original scores remain the development results. Listening review is still needed to classify the low-level audio, and any change to speech detection needs independent testing with quiet speech and verified room tone.

### Speech detection development comparison

An onset floor of −50 dBFS reduced AppTek chunks outside annotated speech from 29 to six, but missed 19 of 48 read-speech clips attenuated by 30 dB. WebRTC mode 2 missed two. Pinned Silero v6.2.2 reduced the out-of-span count to seven and submitted all 48 quiet clips. The Parakeet recognizer returned an empty transcript on one of those 48 clips with Silero. [Pinned Silero implementation](https://github.com/snakers4/silero-vad/tree/60b7ffa243625ebdc1070275a29f18c87843786a) · [Comparison data](speech-detection-development.json)

| Development input | Recognizer | Reference words | WebRTC mode 2 WER | Silero WER |
| --- | --- | ---: | ---: | ---: |
| Five AppTek Opus uploads | Parakeet INT8 | 473 | 33.19% | 23.04% |
| Same five AppTek references, original WAV | Cohere Transcribe INT8 | 473 | 33.19% | 22.20% |
| 48 read-speech clips, original level | Parakeet INT8 | 348 | 36.49% | 26.72% |
| 48 read-speech clips, attenuated by 30 dB | Parakeet INT8 | 348 | 37.93% | 33.62% |
| Same 48 clips, one half attenuated by 30 dB | Parakeet INT8 | 348 | 42.53% | 43.68% |
| 24 authored technical speech clips | Parakeet INT8 | 510 | 8.82% | 12.16% |

Each pair used the same recognizer and PCM with an empty glossary. The comparison used the worker's chunk cap and padding. Silero submitted zero of 20 generated non-speech minutes. WebRTC submitted 148 seconds and Parakeet returned 84 words. The 26 staged BUT recordings remain unreviewed, with 380 ms submitted by WebRTC and zero by Silero. The release silence gate still measures insertions with speech detection bypassed on verified recordings. [Release protocol](../../../docs/rfcs/007-speech-recognition.md#metrics-and-release-gates) · [Reproduction](../../asr/README.md#compare-the-silero-speech-detector-locally)

A follow-up kept the 300 ms pre-roll and let Silero wait 600 ms after speech activity before ending a chunk. On the 24 authored clips this reduced chunks from 43 to 24, errors from 62 to 45 and increased exact term matches from 30 to 33 of 60. It reduced errors from 117 to 100 after uniform 30 dB attenuation and from 152 to 142 with half-clip attenuation. On the five AppTek WAVs, chunks fell from 52 to 33 and errors rose from 106 to 116. On the paired two-hour NIST upload, the longer pause cut Silero's chunk count from 1,637 to 651 and finished in 420.31 seconds. [End-of-speech comparison](speech-detection-development.json) · [Full-upload results](long-development.md#two-hour-nist-lecture-on-parakeet)

## Cohere local CPU measurement · 24 November 2026

Cohere Transcribe INT8 processed the same five AppTek development clips. The local sherpa-onnx 2.0.3 configuration returned text, with a pooled WER of 32.98% and a 95% speaker-group interval of 19.84–56.45%. Decoding and recognition took 57.07 seconds across 285.9 audio seconds. The complete local invocation took 82.61 seconds including startup and file verification. The run used four CPU threads in a network-isolated Linux container on an Intel Core Ultra 7 258V and incurred no hosted charges. [Pinned model and configuration](../../asr/README.md#local-cohere-int8-comparison)

[Long-recording development diagnostics](long-development.md) track public input, runtime and timestamp coverage. The [adult read-English diagnostic](read-speech-development.md) records matched local results against publisher prompts. The [source audit](../../asr/LICENSES.md#apptek-coverage-audit) records independent-group coverage after accounting for development exposure.

## Canary-Qwen local CPU measurement · 24 November 2026

Canary-Qwen 2.5B Q8_0 returned text for all five AppTek clips. It made 125 word errors across 473 reference words, for 26.43% WER and a pooled 95% speaker-group interval of 18.31–39.49%. The four-thread run used transcribe.cpp 0.4.2 in a network-isolated Linux container. Other runs shared the host, so the measurements describe accuracy on these clips. [Pinned model and reproduction](../../asr/README.md#local-canary-qwen-q8-comparison)

The paired glossary diagnostic measured recall and extra term matches for Granite, Whisper, SOV and Qwen3 on 24 authored synthetic clips. Qwen3 system context raised exact recall from 40 of 60 to 60 of 60 and reduced WER from 8.63% to 1.18% with zero extra term matches. The pinned Qwen3 aligner separately estimated positive word intervals for 95.51% of plain words and 98.82% of glossary words on those outputs. Held-out glossary evidence and independent timing labels remain pending. [Glossary and alignment results](glossary-development.md)

## SOV-Transcribe-1 on M6 Metal · 24 November 2026

The pinned TypeWhisper 4-bit conversion made 108 errors across 473 reference words on the five frozen AppTek development clips. Pooled WER was 22.83% with a 95% speaker-group interval of 15.56–29.04%. The M6 processed 285.88 audio seconds in 45.70 seconds including 3.90 seconds of model setup. Peak MLX memory was 15.14 GiB. The separate synthetic glossary trial improved exact term recall from 46 of 60 to 60 of 60 with zero extra matches. The port has no native word times, and CUDA, verified room tone and held-out accuracy remain pending. Both runs used local inference and incurred no hosted charges. [Aggregate measurements](sov-mlx-development.json) · [Reproduction](../../asr/README.md#sov-transcribe-1-on-apple-metal)

## Whisper large-v3 on M6 Metal · 24 November 2026

The M6 trial used the same five pinned AppTek development clips and 473 reference words as the archived CPU baseline. The Metal configuration used MLX Whisper 0.4.3, FP16, greedy English decoding and the shared VAD with native word timestamps. It processed 285.88 audio seconds in about 44.5 seconds at concurrency one, including model load. The earlier Linux CPU INT8 run used beam size five and recorded 808.72 seconds for recognition after model initialization. [Reproduction and asset digests](../../asr/README.md#whisper-large-v3-on-apple-metal) · [Publisher checkpoint](https://huggingface.co/mlx-community/whisper-large-v3-mlx/tree/49e6aa286ad60c14352c404340ded53710378a11)

| Development slice | Reference words | M6 Metal WER | Archived CPU WER |
| --- | ---: | ---: | ---: |
| Chinese-accented | 94 | 24.47% | 24.47% |
| Indian-accented | 94 | 12.77% | 14.89% |
| Scottish | 111 | 27.93% | 17.12% |
| Southern US | 113 | 29.20% | 26.55% |
| General American | 61 | 86.89% | 93.44% |
| Pooled | 473 | 32.14% | 30.23% |

The pooled M6 speaker-group interval was 19.76–54.90%. MLX returned 510 normalized words with valid timestamps out of 517 emitted words, and starts were monotonic in every clip. A 45.13-second repeat reproduced the word-error and timing counts after adding a check for alternate weight files. Each slice contains one group. Accurate word boundaries still require human anchors. The software, decoder and hardware differ across runs. [Aggregate measurements](whisper-mlx-development.json)

The fixed-point decoder trial confirmed identical PCM and chunk offsets for all five clips on Metal and Linux. Greedy decoding yielded 32.14% WER on Metal FP16 and 32.56% on CTranslate2 CPU FP32. The pooled gap was 0.42 percentage points. The Chinese-accented development slice differed by 2.13 points, and the other four slices had equal WER. Recognition took 43.85 seconds on Metal and 890.09 seconds on Linux. [Matched-PCM development results](whisper-matched-pcm-development.json)

### Matched Metal and CUDA development trial

The Apple M6 and the RTX 5090 received identical decoded PCM chunks and offsets for all five AppTek development clips. Both used the same Whisper large-v3 FP16 files, MLX 0.32.4, MLX Whisper 0.4.3 and fixed-point FFmpeg 9.0.2 decoder. The two backends produced identical text for every clip and the same 152 errors over 473 reference words (32.14% WER). They returned the same 510 word labels with positive, bounded intervals. Seven intervals differed by 20 ms at one endpoint. The 285.88 seconds of audio took 44.67 seconds on Metal and 18.00 seconds on CUDA on the first capture, including model load in the first recognition call. Both hosts used local models and made zero hosted recognition requests. [Pinned procedure](../../asr/README.md#matched-metal-and-cuda-comparison) · [Matched CUDA measurements](whisper-matched-cuda-development.json)

The trial uses one development group per accent. The parity release gate requires the frozen held-out comparison and independently verified long-form timing. The CTranslate2 serving profile has separate evidence requirements.

## Parakeet v2 on M6 Metal · 24 November 2026

Parakeet MLX 0.7.0 processed the five frozen AppTek clips in 5.89 seconds including model setup. A 2.87-second repeat returned the same 138 errors over 473 words for 29.18% pooled WER. The 95% speaker-group interval was 20.12–42.06%, and every emitted word had a valid timestamp. Each accent slice has one independent development group. The same FP32 greedy configuration processed the verified two-hour court recording in 74.89 seconds including setup and verification. All 20,819 normalized words across its 658 chunks had valid timing intervals, and the starts were monotonic. The CUDA comparison and checks against human timing anchors are pending. No hosted processor handled the recordings. [Reproduction](../../asr/README.md#parakeet-tdt-06b-v2-on-apple-metal) · [Aggregate Parakeet Metal measurements](parakeet-mlx-development.json)

## Non-speech development diagnostic · 24 November 2026

Parakeet INT8 and Whisper large-v3 CPU INT8 each completed the same 40 nonzero, 30-second clips. Both ran in network-isolated Linux containers capped at two CPUs. The evaluator passed every sample directly to each recognizer with VAD bypassed and recorded the exact runtime and inventory digests. Signal generation used NumPy 2.5.5 and SciPy 1.18.1. [Reproduction](../../asr/README.md#local-non-speech-diagnostic) · [Aggregates and runtime hashes](non-speech-development.json)

| Condition | Audio minutes | Parakeet inserted words | Whisper inserted words | Default worker VAD forwarded (s) |
| --- | ---: | ---: | ---: | ---: |
| Shaped hiss | 5 | 0 | 20 | 3.80 |
| 50 Hz hum | 5 | 0 | 10 | 3.60 |
| 60 Hz hum | 5 | 0 | 5 | 3.98 |
| Ventilation-like noise | 5 | 0 | 20 | 136.62 |
| Total | 20 | 0 | 55 | 148.00 |

Parakeet returned 0 inserted words per minute. Whisper returned 2.75, above the 0.5 threshold in RFC-007. The VAD column is a separate chunking measurement on the same bank. These results describe generated development audio and the named CPU configurations. The release runs still need the frozen evidence and serving runtimes.

The BUT ReverbDB review intake staged 26.00 minutes of recorded office background with distinct PCM hashes across 26 files from two sessions. The screening VAD marked 3.06 seconds in total and found activity after the first second in one clip. This screen prioritizes passages for listening. Human confirmation and frozen comparison membership are pending. [Source and rights](../../asr/LICENSES.md#but-reverbdb-room-tone) · [Aggregate intake](but-room-tone-review.json)

The Sescape catalog added 14.18 minutes of checksum-verified browsing audio across four further environments for listening review. The original creators published the recordings under CC0. These previews have no frozen split or ASR results. [Original sources and aggregate intake](sescape-room-tone-review.json)

## Additional accent sources under review

The EdAcc intake linked 40 published test recordings into 30 independent groups. It staged 156 conversational excerpts with 3,212 words across nine groups. The staged counts are two Chinese, two Indian English, one Scottish English and four Mainstream US English groups. The US groups need curator confirmation for the General American control. Listening review and protocol admission are pending. The aggregate contains zero recognition runs and zero frozen split assignments. [Source audit](../../asr/LICENSES.md#edacc-conversational-reference-audit) · [Aggregate intake evidence](edacc-review.json)

The Scottish VCTK intake contains 875 private WAVs totaling 6,149 prompt words across 19 adult speakers. The material is staged for verbatim reference review. In the CORAAL Atlanta, Princeville and Valdosta transcripts, 40 primary speakers each have at least 320 words in candidate single-speaker windows. CORAAL product-evaluation rights and clip-level checks are pending. Neither source has entered the frozen scorecard. [Scottish review intake](../../asr/README.md#scottish-reference-review) · [CORAAL source audit](../../asr/LICENSES.md#coraal-metadata-and-transcript-audit)

The DASS2019 review intake staged 791 Southern US clips from 32 historical interviews, with 11,181 words in the publisher's manual transcripts. A local screen found enough candidate text from 63 of the 64 informants. Source and output hashes, cut points and interview links are recorded in the private manifest. [DASS2019 source audit](../../asr/LICENSES.md#dass2019-historical-southern-us-interviews)

Revision 6 reserved four whole interviews for local development. Parakeet INT8 measured 29.48% WER across 1,367 words, with a speaker-group 95% interval of 16.67–42.31%. Whisper large-v3 FP16 on Apple Metal measured 32.26%, with an interval of 20.76–43.78%. Both processed all 97 clips and received identical 16 kHz PCM and chunk offsets. Their normalized output word timestamp coverage was 99.40% and 98.42% respectively. The 28 remaining interviews await reference and cut-point review. [Development comparison](dass-southern-development.json) · [Reproduction](../../asr/README.md#reserved-development-interviews)

The NPTEL2020 Pure Set archive spans 970 technical-lecture video IDs and contains 1,000 corrected excerpts. A historical per-video attribution license label is present on 235 excerpts. Those excerpts require source-specific rights and lecturer identity checks before use. [NPTEL2020 source audit](../../asr/LICENSES.md#nptel2020-pure-set-audit)

The TIE Shorts intake staged 108 NPTEL technical lecture clips linked to historical per-video attribution labels. The clips cover 55 lecturer IDs and 5,794 words. The publisher's test metadata shares all 280 of its lecturers with training, so any admitted material requires the project split by lecturer. Confirm recording and caption rights and listen to the references before scoring. [TIE Shorts audit](../../asr/LICENSES.md#tie-shorts-technical-lecture-audit) · [Aggregate intake evidence](nptel-tie-review.json)

LecTrans provides human-corrected English reference text for 162 published minutes across 17 lectures. The reference file has 845 rows with start offsets, including 308 rows from six MIT OpenCourseWare lectures. The PyVideo audit found 24 companion subtitle files that differ from their machine originals, with history documenting partial review. These sources supply candidates for reference review. Recording rights and speaker and timing verification are still required. [Source register](../../asr/LICENSES.md#human-edited-lecture-reference-candidates) · [Aggregate counts](lecture-reference-review.json)

A 107.5-minute NIST technical webinar and both published 15-minute caption windows are staged locally for long-recording reference review. Its 2,176 timed captions provide a starting point for alignment. The release drift gate still requires verified verbatim references and word anchors. No ASR runs used these windows. [Public long-recording sources](../../asr/LICENSES.md#public-long-recordings-with-publisher-transcripts)

The NIST Handbook 133 technical webinar provides 127 minutes and 40 seconds of continuous training audio. The local Parakeet INT8 run verified and recognized the exact two-hour upload in 404.01 seconds with 99.29% word timing coverage. The first and last 15 minutes of that upload are staged with the publisher captions for independent review. The development run leaves the serving-runtime, verbatim reference and word-anchor gates pending. [Source and rights](../../asr/LICENSES.md#nist-handbook-133-technical-lecture) · [Development run](long-development.md#two-hour-nist-lecture-on-parakeet)

The Earnings22 intake adds one continuous 123-minute reference-review candidate. Both 15-minute windows have been cut from the same decoded PCM clock and checked for exact duration. The human reference and the separate machine alignment are staged for listening review. Audio rights, reviewed word anchors and release runtime measurements remain pending. [Earnings22 source audit](../../asr/LICENSES.md#earnings22-two-hour-review-intake)

The Earnings21 intake stages two separate public calls of 81.45 and 78.49 minutes outside the 24-call component linked to the earlier development recording. Four sample-exact review windows contain human transcript drafts and 77 blank timing prompts. Legacy recognizer timings guide the search bands. Human reference corrections, timing labels and recording rights confirmation are pending. [Earnings21 intake and reproduction](../../asr/README.md#earnings21-window-review) · [Window evidence](earnings21-window-review.json)

## Checkpoint requirements for large models

The verified local Linux environment has 16.50 GB of RAM and the host reports Intel Arc graphics. NVIDIA's smallest published Nemotron 3.5 Transcribe GGUF decoder and the required encoder together total 22.02 GB before inference buffers. Salesforce's published SOV-Transcribe-1 BF16 shards total 53.28 GB. The M6 measurement uses the 15.6 GB 4-bit conversion. [NVIDIA GGUF files and hardware targets](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-GGUF) · [Salesforce checkpoint and runtime](https://huggingface.co/salesforce-sovereign-intelligence/SOV-Transcribe-1) · [TypeWhisper conversion](https://huggingface.co/TypeWhisper/SOV-Transcribe-1-4bit/tree/eb6a7fe512832ef16e6c5e83e6904540ec601618)

The M6 verified all 17 files in the 21.58 GB NVIDIA Nemotron NVFP4 checkpoint, including the native CTC word-alignment head and its embedded tokenizer. It also verified the pinned runtime and audio for the five AppTek and 24 synthetic glossary clips. MLX Audio reports approximately 24.4 GB for the loaded checkpoint. The shared 32 GiB M6 had about 14.3 GiB of free or file-backed memory with production inference resident. The 55-minute monitor ended without reaching 25 GiB of headroom, so it recorded no model startup or recognition results. [Pinned checkpoint](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-NVFP4/tree/66c6adc4020179567074d0399cda2a4eeb2bb347) · [MLX Audio memory and timing notes](https://github.com/Neywa-Labs/mlx-audio/blob/19c519a3ed4581e82217fef8c492deb3e3b9dead/mlx_audio/stt/models/nemotron_transcribe/README.md) · [Reproduction](../../asr/README.md#nemotron-35-transcribe-on-apple-metal)

The official IQ4_NL CPU build retains the CTC head in its encoder. Both GGUF files, the runtime archive and the synthetic input passed checksum verification. NeMo-Speech.cpp 0.3.0 started in the four-CPU Linux container. Docker recorded an out-of-memory event at the 11 GiB container limit and the recognizer exited with status `-9`. No transcript or timings were returned for the 6.90-second input. The run incurred no hosted charges. [CPU observation](nemotron-gguf-cpu-preflight.json) · [Reproduction](../../asr/README.md#nemotron-35-transcribe-cpu-preflight)
