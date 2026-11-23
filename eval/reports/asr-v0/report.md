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
| qwen3-asr-1.7b | — | — | — | Pending measurement |
| granite-speech-5.0-2b | — | — | — | Pending measurement |
| cohere-transcribe-03-2026 | — | — | — | Pending measurement |
| canary-qwen-2.5b | — | — | — | Pending measurement |
| parakeet-tdt-0.6b-v2 | 27.27% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |
| sov-transcribe-1 | — | — | — | Pending measurement |
| whisper-large-v3 | 30.23% | — | — | complete comparison, accent wer, accent ratio, prospective wer, glossary, silence, long form, runtime, cost |

## Development WER by accent

| Candidate | Chinese | Indian | Scottish | Southern US | General American |
|---|---:|---:|---:|---:|---:|
| parakeet-tdt-0.6b-v2 | 22.34% | 13.83% | 30.63% | 32.74% | 39.34% |
| whisper-large-v3 | 24.47% | 14.89% | 17.12% | 26.55% | 93.44% |

The JSON report includes per-slice counts, 95% intervals and gate outcomes.

[Long-recording development diagnostics](long-development.md) track public input, runtime and timestamp coverage outside the frozen release scorecard. The [source audit](../../asr/LICENSES.md#apptek-coverage-audit) records why AppTek's callers alone cannot meet the independent-group gate.
