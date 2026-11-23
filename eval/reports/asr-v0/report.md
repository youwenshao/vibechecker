# ASR v0 · Lecture transcription

Release gate pending. RFC 007 requires two passing models in independent failure domains.

| Candidate | Dev WER | Worst held-out slice WER | Prospective WER | Gates |
|---|---:|---:|---:|---|
| scribe-v3 | — | — | — | Pending measurement |
| assemblyai-stt-3.7 | — | — | — | Pending measurement |
| gemini-3.5-transcribe | — | — | — | Pending measurement |
| soniox-async-v6 | — | — | — | Pending measurement |
| nova-3 | — | — | — | Pending measurement |
| speechmatics-enhanced | — | — | — | Pending measurement |
| azure-llm-speech-202609 | — | — | — | Pending measurement |
| deepseek-asr | — | — | — | Pending measurement |
| nemotron-3.5-transcribe | — | — | — | Pending measurement |
| qwen3-asr-1.7b | 21.78% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| granite-speech-5.0-2b | 39.96% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| cohere-transcribe-03-2026 | — | — | — | Pending measurement |
| canary-qwen-2.5b | — | — | — | Pending measurement |
| parakeet-tdt-0.6b-v2 | 27.27% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| sov-transcribe-1 | — | — | — | Pending measurement |
| whisper-large-v3 | 30.23% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |

## Development WER by accent

| Candidate | Chinese | Indian | Scottish | Southern US | General American |
|---|---:|---:|---:|---:|---:|
| qwen3-asr-1.7b | 11.70% | 19.15% | 27.03% | 16.81% | 40.98% |
| granite-speech-5.0-2b | 41.49% | 15.96% | 24.32% | 32.74% | 116.39% |
| parakeet-tdt-0.6b-v2 | 22.34% | 13.83% | 30.63% | 32.74% | 39.34% |
| whisper-large-v3 | 24.47% | 14.89% | 17.12% | 26.55% | 93.44% |

The JSON report includes observation counts and gate outcomes. Confidence intervals require at least two independent groups in a comparison.

## Granite and Qwen3 local CPU measurements · 24 November 2026

Both models processed the same five frozen AppTek development clips and 473 reference words as the Parakeet and Whisper runs above. The new runs used llama.cpp b12651 in a network-isolated Linux container on an Intel Core Ultra 7 258V. Each used four CPU threads and one slot. Both models used Q8_0 text weights. Granite used its publisher's F16 projector and Qwen3 used a Q8_0 projector. [Pinned configuration and reproduction](../../asr/README.md#local-granite-and-qwen3-comparison)

| Configuration | WER | 95% pooled interval | Recognition wall time | Local server startup |
| --- | ---: | ---: | ---: | ---: |
| Qwen3-ASR 1.7B Q8_0 | 21.78% | 15.35–29.92% | 97.53 s | 16.62 s |
| Granite Speech 5.0 2B Q8_0 | 39.96% | 23.14–71.91% | 157.01 s | 15.11 s |

Recognition time covers audio decoding and chunking after server startup. No vendor charges were incurred. These runs collected text only. Granite supports keyword prompts. A term-recall comparison still requires an annotated glossary. The General American excerpt is a single clip with 61 reference words and 28 submitted speech chunks. Insertions accounted for 57 of Granite's 71 errors there. Per-accent confidence intervals require additional independent groups. The release decision still requires the frozen and prospective comparisons and two passing failure domains.

[Long-recording development diagnostics](long-development.md) track public input, runtime and timestamp coverage. The [adult read-English diagnostic](read-speech-development.md) records matched local Parakeet and Qwen3 results against publisher prompts. The [source audit](../../asr/LICENSES.md#apptek-coverage-audit) records independent-group coverage after accounting for development exposure.

## Additional accent sources under review

The Scottish VCTK intake contains 875 private WAVs totaling 6,149 prompt words across 19 adult speakers. The material is staged for verbatim reference review. In the CORAAL Atlanta, Princeville and Valdosta transcripts, 40 primary speakers each have at least 320 words in candidate single-speaker windows. CORAAL product-evaluation rights and clip-level checks are pending. Neither source has entered the frozen scorecard. [Scottish review intake](../../asr/README.md#scottish-reference-review) · [CORAAL source audit](../../asr/LICENSES.md#coraal-metadata-and-transcript-audit)
