# Phase 3 · Lecture transcription evidence

## Research and deployment prerequisites

- The preregistered protocol and source register are in RFC 007 and `eval/asr/LICENSES.md`. Prospective test recordings and processor permissions are pending intake.
- On Windows, run `& ./ops/media/Set-LocalCredentials.ps1` from a local PowerShell terminal. It writes provider keys to the ignored root `.env.local` using masked prompts. Set the non-secret Azure Speech region separately if using Azure.
- For Modal, use a worker-only secret called `vibechecker-media`. Include only the provider keys that the approved run needs. Keep it separate from `vibechecker-inference`.
- The M6 worker reads provider keys from a separate `~/vibechecker/media-service.json` with mode `0600`. It reads the inference HMAC key from the existing `service.json` to check Deep admission headroom locally.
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

The long-recording development trial processed 7,200 seconds of verified mono Opus in 373.99 seconds on local CPU, including Parakeet startup. Every normalized hypothesis word had a corresponding timing. The sample is continuous public oral argument. This trial excludes DeepSeek, Storage and serving queue time. [Long-recording diagnostics](../../eval/reports/asr-v0/long-development.md) · [Source rights and coverage](../../eval/asr/LICENSES.md)

The offline DeepSeek replay used the same two-hour recording and archived recognition. The worker built 11 cleanup, summary and translation requests totaling 78,130 locally counted input tokens. The encrypted transcript preserved the archived word timings. All responses were fixtures, so live usage and latency remain pending. [Request replay](../../eval/reports/asr-v0/cost.md#deepseek-request-replay)

The Earnings22 publisher intake verified 7,407.047 seconds of decoded audio and two sample-exact 15-minute windows for manual reference review. It includes the human transcript and separate candidate timings from the publisher's forced alignment. Audio rights and verified first and last window anchors still need confirmation. [Source evidence](../../eval/asr/LICENSES.md#earnings22-two-hour-review-intake)

The EdAcc intake verified 9,289 timed turns with the publisher's original annotations and linked 40 recording IDs into 30 test groups. Nine groups met the local screen and yielded 156 staged clips and 3,212 reference words for listening review. The intake used bounded public downloads and local FFmpeg. `pnpm verify` passed, as did 22 Playwright tests, 176 Python tests with one skip, and 35 engine tests in the M6 Metal environment. [EdAcc source audit](../../eval/asr/LICENSES.md#edacc-conversational-reference-audit) · [Aggregate evidence](../../eval/reports/asr-v0/edacc-review.json)

The TIE Shorts intake joined a pinned NPTEL lecture release to older video-specific attribution labels and staged 108 checksum-verified WAVs for local review. The source test split overlaps training on every lecturer ID. The project scorecard still requires rights and reference review and a disjoint split. The verification commands passed with 176 Python tests, one Python skip, 22 Playwright tests and 35 M6 engine tests. [TIE Shorts source audit](../../eval/asr/LICENSES.md#tie-shorts-technical-lecture-audit) · [Aggregate evidence](../../eval/reports/asr-v0/nptel-tie-review.json)

The frozen 20-minute generated non-speech bank produced zero inserted words with local Parakeet INT8 and 55 with local Whisper large-v3 CPU INT8. The runs bypassed VAD. A separate default worker VAD run forwarded 148 seconds, mostly from the ventilation-like clips. These measurements belong to development. [Non-speech results](../../eval/reports/asr-v0/report.md#non-speech-development-diagnostic--24-november-2026)

The timestamp adapter regression test passed with the media suite. In Linux, the full Python suite passed 136 tests with one MLX skip. `pnpm verify` and all 22 Playwright tests passed. The lecture and study browser tests used test backends. `asr report --enforce` still returned exit status 1 for the current development inventory.

The Qwen3-ASR 1.7B and Granite Speech 5.0 2B configurations completed the same five AppTek clips in network-isolated CPU runs. They measured 21.78% and 39.96% WER. Both use pinned Q8_0 weights and text-only transcription through a local llama.cpp server. The shared runtime is one ASR failure domain. The updated development scorecard still closes release admission. [Matched measurements](../../eval/reports/asr-v0/report.md#granite-and-qwen3-local-cpu-measurements--24-november-2026)

After adding both model configurations, `pnpm verify` and all 22 Playwright tests passed. The Linux Python suite passed 137 tests with one MLX skip.

Whisper large-v3 on M6 Metal measured 32.14% WER and 98.65% normalized word timing coverage on the same five AppTek development clips as the archived CPU run. It used FP16 and greedy decoding. The archived CPU run measured 30.23% with INT8 and beam size five. The signed headroom probe returned HTTP 404 on the installed M6 inference service. A measured off-peak capacity and the matched CUDA comparison remain pending. [Metal development measurements](../../eval/reports/asr-v0/report.md#whisper-large-v3-on-m6-metal--24-november-2026)

The same Metal configuration verified and recognized 7,200 seconds of public court audio in 892.99 seconds with 99.53% normalized timing coverage. The run excludes Storage, queue and post-processing time. [Two-hour Metal measurement](../../eval/reports/asr-v0/long-development.md#the-same-two-hours-on-whisper-large-v3-metal)

## Backend rollout prerequisites

- Signed admission uses `POST /v1/transcriptions`. Sign the full `GET /v1/transcriptions/{id}/events?owner={ownerId}` path and query when polling for status. The API streams only job identifiers, stages, counters and fixed error codes.
- Set `MEDIA_RELEASE_REPORT` and a dedicated `MEDIA_KEK` to enable a configured inference service. Admission takes its monthly audio limit from the passing report. The optional `MEDIA_MONTHLY_AUDIO_SECONDS` setting can lower the limit. Keep the media key stable for the transcript retention period. Queue requests and transcript bodies use separate authenticated encryption contexts. [Release workload inputs](../../eval/asr/README.md#measure-and-bind-the-upload-budget)
- A synthetic frozen comparison exercised the report and passing-release reader. The signed API fixture checked that capabilities and the quota RPC use the same capped allowance. Enforcing the report against the archived AppTek development comparison left the production pair and quota unset. Isolated Supabase Postgres 17 passed 23 admission and 25 worker assertions using local Storage metadata fixtures.
- Store the project Storage endpoint and service credential under `vibechecker_media_storage_url` and `vibechecker_media_storage_key` in Vault before enabling uploads. The cleanup job calls the Storage API every minute and starts removing stale uploads after 23 hours and 50 minutes.
- Live worker rollout and production admission remain pending. Phase 4 uses the selected Phase 3 model for the narration round-trip metric.

## Queue worker verification

The worker downloads an owner-bound upload into an anonymous temporary file and decodes it before using providers. It checks the actual Opus duration against the admitted audio seconds. It renews a 90-second PGMQ lease every 20 seconds, sends stage and transcription progress, and acknowledges the queue in the transaction that stores a terminal state. A successful result stores the encrypted transcript in that transaction. The worker requests audio deletion after the acknowledged transaction. The Storage sweep covers failed deletions and uploads past the deadline.

- The worker SQL suite passed 25 isolated Postgres assertions covering lease renewal, stage progress, deferral, reclaim, rejection of stale and duplicate writes, encrypted completion, queue acknowledgement and terminal deletion eligibility. The 23 original Phase 3 assertions and existing SQL checks passed.
- Two simultaneous database transactions tried to claim the same waiting job. Exactly one received a lease.
- The Windows worker integration decoded an Opus fixture using FFmpeg and FFprobe with fake ASR, DeepSeek and Storage. It verified fallback, encrypted persistence before deletion, duration quota enforcement, deferral, lost lease and retryable Storage failure.
- The full Linux Python suite passed 119 tests, with the MLX backend suite skipped in that container. All 35 engine tests passed on the M6. `pnpm verify` and all 18 existing Playwright checks passed.
- Both Modal worker configurations loaded locally with synthetic passing reports. The actual development report rejected scheduled deployment. Modal execution and live M6 worker behavior remain unverified.

### Worker configuration after release eligibility

- The workers and inference admission read a passing RFC-007 report at `MEDIA_RELEASE_REPORT`. The current development report keeps them disabled. Implemented production adapters cover Scribe v3, AssemblyAI STT-3.7 and Whisper large-v3 on L4. Provider selection remains open.
- A passing report embeds the exact evaluated configurations for both recognizers. Before opening the queue, the worker checks the FFmpeg version, adapter and audio code, package versions and any local weight checksums. Scribe takes its logging setting from the evaluated configuration. `MEDIA_SCRIBE_ZERO_RETENTION`, if set, must agree with it. Verify the worker environment before enabling inference admission, including the M6 environment when enabling off-peak work. [Capture and report instructions](../../eval/asr/README.md#record-model-evidence)
- A local smoke test ran the Modal hosted entry point using the installed FFmpeg and a synthetic release report. A matching configuration reached the mock queue. A conflicting Scribe retention setting stopped it before claim, and the checked-in development report refused scheduled deployment. The Python regression suite also checked decoder, package, and weight mismatches and rejection of a CPU Whisper snapshot for the CUDA worker.
- When deploying `modal/media.py`, set `MEDIA_MODAL_MODE` to `hosted` or `whisper` to match the eligible pair and `MEDIA_RELEASE_REPORT` to the local frozen report for the image. The worker secret supplies Supabase service access, `MEDIA_KEK`, DeepSeek and credentials for the selected processors. The Whisper profile mounts `vibechecker-media-weights` and reads the pinned model directory from `MEDIA_WHISPER_WEIGHTS`. The scheduled dispatcher checks for visible jobs and an existing Modal backlog before starting another invocation.
- Run `ops/m6/media_worker.py` under the existing service account for an eligible hosted pair. Its JSON settings contain worker credentials and `MEDIA_OFFPEAK_TIMEZONE`, `MEDIA_OFFPEAK_START_HOUR` and `MEDIA_OFFPEAK_END_HOUR` as strings. Its runtime needs FFmpeg and FFprobe on `PATH`. It checks the signed loopback endpoint before claiming and between provider requests, and returns its lease if the window closes or Deep becomes active or queued.

## Lecture interface design pass

- Give upload its own visible form, with the recording filename, duration, glossary and optional outputs before submission. Use the existing keyboard focus treatment and a plain file input action. Keep encoding, upload and transcription states readable without colour. [ElevenLabs upload](https://mobbin.com/screens/8e18221f-2cf9-4d68-ad4b-98a8351ad2c7) · [Otter upload progress](https://mobbin.com/screens/41aeb55d-ebb5-4cdb-9852-76b681cf2899)
- Show date, duration and job status in a compact list that reflows into stacked rows on small screens. Use VibeChecker’s paper surfaces, existing display type and focus rings. The Inspo archive informed spacing and grouping for the workspace. [ElevenLabs library](https://mobbin.com/screens/2f2fa146-3acd-418c-bff5-f31d6cfb1c66) · [Inspo archive](https://inspomcp.dev/)
- Keep the transcript prominent and put the export action beside the output switcher. Use monospaced timestamps on paragraphs and captions. Timestamps remain useful as references into the student’s original recording after server audio deletion. [Mistral transcript and downloads](https://mobbin.com/screens/e437de43-5a95-43bd-8f7d-7e391f3e1c39) · [Descript exports](https://mobbin.com/screens/cf09f8af-1437-4154-a51b-3d908eb67e52) · [21st transcript component](https://21st.dev/@aadixc0de/components/transcript)

## Lecture workspace verification

- The web runtime queries the signed GET /v1/transcriptions/capabilities endpoint at FALLBACK_INFERENCE_URL. Configure the release, quota and media key on that inference service. Set the matching MEDIA_KEK on the web runtime for transcript reads. New uploads are disabled when the capability is unavailable. Members can still read saved transcripts from Supabase.
- Turnstile and remaining monthly quota are checked before an object-scoped upload token is issued. The browser uploads to Supabase's signed TUS endpoint, and an owner-, job- and duration-bound receipt authorizes enqueue. An interrupted transfer resumes within the current tab. Raw recordings and glossary source files are processed on-device. [Supabase signed TUS configuration](https://github.com/supabase/supabase/blob/master/examples/storage/resumable-upload-signed-uppy/index.html)
- The local build copies pinned FFmpeg and PDF.js browser assets for on-device processing. The FFmpeg wrapper and unmodified WebAssembly core are from the upstream releases. The PDF export uses Noto Sans CJK HK when the content needs those glyphs. [FFmpeg wrapper source](https://github.com/ffmpegwasm/ffmpeg.wasm/tree/v0.12.15) · [FFmpeg core source and build](https://github.com/ffmpegwasm/ffmpeg.wasm/tree/v0.12.10) · [PDF.js source](https://github.com/mozilla/pdf.js) · [Noto Sans CJK licence](https://github.com/notofonts/noto-cjk/blob/Sans2.004/LICENSE)
- Chromium verified both encoding paths. The mock Storage server accepted part of a TUS chunk before failing it, and the upload resumed from the accepted offset. It then exercised encrypted transcript reads, PDF, DOCX, Markdown and SRT downloads, search, renewal, deletion, quota and cross-account denial. The transcript view passed axe and the downloaded PDF yielded both English and Traditional Chinese text. All 20 Playwright tests passed with two workers. The Linux Python suite passed 120 tests with one MLX skip.
- The English and zh-HK privacy pages name the configured speech processors and describe DeepSeek processing in mainland China. Confirm the eligible providers' actual retention terms and account settings before enabling public uploads.
