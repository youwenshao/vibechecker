# Phase 3 · Lecture transcription evidence

## Research and deployment prerequisites

- The preregistered protocol and source register are in RFC 007 and `eval/asr/LICENSES.md`. Prospective test recordings and processor permissions are pending intake.
- On Windows, run `& ./ops/media/Set-LocalCredentials.ps1` from a local PowerShell terminal. It writes provider keys to the ignored root `.env.local` using masked prompts. Set the non-secret Azure Speech region separately if using Azure.
- For Modal, use a worker-only secret called `vibechecker-media`. Include only the provider keys that the approved run needs. Keep it separate from `vibechecker-inference`.
- On M6, add the required provider keys to the private configuration read by `ops/m6/start.py` only when the corresponding worker is enabled. Keep worker keys out of web and inference environments. The M6 may process media only when the Deep admission scheduler can spare capacity.
- Phase 3 release requires the frozen evaluation and a primary and fallback that pass RFC 007. Processor disclosures and quotas depend on that result.

## Measurements on 24 November 2026

| Check | Result |
|---|---|
| Hosted ASR contract | Scribe v3, AssemblyAI STT-3.7 and DeepSeek ASR each transcribed all 17 words of one synthetic recording. Scribe and AssemblyAI each returned 17 timed words. DeepSeek returned text and duration. |
| Public AppTek development comparison | Five diarization excerpts, one per accent, totaled 285.9 seconds and 473 reference words. Parakeet int8 on local Linux CPU measured 27.27% WER in 69.17 seconds. Whisper large-v3 int8 on the same host measured 30.23% WER in 808.72 seconds. Runtime totals exclude model initialization. |
| Release enforcement | `asr report --enforce` exited with status 1. Frozen held-out accent coverage, long-form anchors and prospective lectures are pending. No primary, fallback or quota is selected. |
| Database | All migrations and existing SQL checks passed on isolated Supabase Postgres 17 with a fixture for the Storage metadata tables. The 23 new pgTAP assertions covered private ownership, duplicate admission, quota, encrypted jobs, expiry and cascade deletion. |
| Storage API cleanup | A local HTTP double received the expected authenticated `DELETE` with the expired object in `prefixes`. The cron function returned one. Hosted Storage deletion and retention are pending deployment verification. |
| Concurrent admission | Two concurrent 40-second uploads against a 60-second allowance produced one queue entry and metered 40 seconds. |
| Python suite | 112 passed, one skipped in the Linux container. Windows Application Control blocked the native spaCy module during full-suite collection. The targeted media and ASR suites passed on Windows. |
| Engine hardware | 35 tests passed on the M6 with the existing Metal environment. The ASR development comparison used CPU. ASR Metal and CUDA parity remain pending. |
| Web regression | `pnpm verify` passed contract checks, TypeScript and all 15 unit tests. All 18 existing Playwright tests passed. |

The development clips use [AppTek's pinned diarization release](https://huggingface.co/datasets/apptek-com/apptek_callcenter_dialogues/tree/82a72903da3c868604f6dc20ddc8788b25ed4f86). The [aggregate report](../../eval/reports/asr-v0/report.md) and [cost model](../../eval/reports/asr-v0/cost.md) record the inputs and coverage. Raw recordings, model weights, references and per-recording predictions are local ignored files. The comparisons use existing local compute. Hosted probes used the existing provider accounts for one short synthetic recording each.

## Backend rollout prerequisites

- Signed admission uses `POST /v1/transcriptions`. Sign the full `GET /v1/transcriptions/{id}/events?owner={ownerId}` path and query when polling for status. The API streams only job identifiers, stages, counters and fixed error codes.
- Set the report-derived `MEDIA_MONTHLY_AUDIO_SECONDS` and dedicated `MEDIA_KEK` to enable a configured inference service. Keep the media key stable for the transcript retention period. Queue requests and transcript bodies use separate authenticated encryption contexts.
- Store the project Storage endpoint and service credential under `vibechecker_media_storage_url` and `vibechecker_media_storage_key` in Vault before enabling uploads. The cleanup job calls the Storage API every minute and starts removing stale uploads after 23 hours and 50 minutes.
- Production queue consumption, M6 scheduling, the lecture library and exports, bilingual public notices and browser verification remain pending. Phase 4 depends on the Phase 3 model and release evidence.
