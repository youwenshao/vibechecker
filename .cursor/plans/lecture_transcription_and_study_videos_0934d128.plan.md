---
name: Lecture transcription and study videos
overview: "Phase 3 runs a pre-registered bake-off of hosted and self-hosted speech-to-text models on accented lecture-style English, publishes a held-out report with costs, then ships upload-based lecture transcription with DeepSeek cleanup, summaries, zh-HK translation, glossary biasing and exports. Phase 4 adds a generator for short vertical study videos: a DeepSeek storyboard rendered with Manim templates, narration chosen by a text-to-speech bake-off led by ElevenLabs, and licensed background clips."
todos:
  - id: rfc007
    content: Write RFC-009 pre-registering speech-to-text candidates, data splits, metrics, gates and cost model
    status: pending
  - id: keys
    content: Securely prompt for DeepSeek, ElevenLabs and vendor keys into the git-ignored .env.local; add names to .env.example; plan the Modal secret and M6 service.json entries
    status: pending
  - id: media-pkg
    content: Scaffold the services/media workspace package with provider adapters, voice-activity chunking and normalisation, and modal/media.py functions
    status: pending
  - id: asr-eval
    content: Build the accent and lecture eval sets with a licence register, and the vibechecker_eval.asr runner with bootstrap intervals and gates
    status: pending
  - id: asr-report
    content: Run the bake-off and publish eval/reports/asr-v0 report and cost analysis naming the primary and fallback models and proposed quotas
    status: pending
  - id: contracts-db
    content: Add transcription contracts and the Supabase migration (bucket, media_jobs, encrypted transcripts, queue, audio deletion cron, quota)
    status: pending
  - id: worker
    content: Implement inference job routes and the worker pipeline (ASR with glossary, DeepSeek cleanup with alignment guard, summary, zh-HK translation), with the M6 off-peak yield
    status: pending
  - id: web-lectures
    content: Build the lectures upload, library, transcript and export UI in English and zh-HK after the design pass; update the privacy pages and RFC-006
    status: pending
  - id: verify-p3
    content: Run pnpm verify, uv run pytest, the database and e2e tests; write phase-3-evidence.md
    status: pending
  - id: rfc008-tts
    content: Write RFC-010 and run the text-to-speech bake-off into eval/reports/tts-v0
    status: pending
  - id: video
    content: Implement the storyboard contract, Manim templates, licensed clip library, ffmpeg composition with captions and C2PA, and the videos UI; write phase-4-evidence.md
    status: pending
isProject: false
---

# Lecture transcription and study videos (Phases 3 and 4)

## Decisions captured

- Transcription: upload only, web only, English with accent robustness. Outputs are a cleaned transcript, summary and notes, Traditional Chinese (HK) translation, course glossary, and exports.
- Self-hosted and hosted models compete in a bake-off. A held-out report decides what ships, and the cost analysis sets quotas afterwards.
- The M6 runs transcription only as an off-peak worker that yields to Deep. Modal handles overflow and GPU models.
- Language model: DeepSeek native API. Its terms are accepted: possible training use, no zero-retention option, storage in mainland China. The privacy pages must disclose this.
- Transcripts get longer encrypted storage, so students can build a semester library.
- Video: built from any text, using programmatic animation and a licensed clip library. Narration comes from a text-to-speech bake-off. Stock and original consented character voices only; no cloning from uploads.
- Order: transcription first, then video.

## Architecture

The rule in `AGENTS.md` stays: Next.js talks only to `services/inference` and Supabase. Every provider call (speech-to-text vendors, DeepSeek, ElevenLabs) happens in a new worker package.

```mermaid
flowchart LR
  Browser -->|"transcode to Opus, resumable upload"| Storage[SupabaseStoragePrivate]
  Browser --> WebApi[NextApiTranscriptions]
  WebApi -->|"Turnstile, quota, HMAC"| Inference[servicesInference]
  Inference -->|enqueue| Queue[SupabaseQueuesPgmq]
  Queue --> ModalWorker[ModalMediaWorker]
  Queue --> M6Worker[M6OffPeakWorker]
  ModalWorker --> Providers[AsrVendorsDeepSeekElevenLabs]
  M6Worker --> Providers
  ModalWorker -->|"envelope-encrypted transcript, delete audio"| Db[SupabasePrivateTranscripts]
  Inference -->|NDJSON progress| WebApi
```

- New uv workspace member `services/media` (package `vibechecker_media`). It holds the provider adapters, voice-activity chunking, text normalisation, DeepSeek post-processing, text-to-speech adapters and the video renderer.
- `eval` gains `vibechecker_eval.asr` and `vibechecker_eval.tts` runners. They reuse `write_report` and `--enforce` from [eval/src/vibechecker_eval/runner.py](eval/src/vibechecker_eval/runner.py).
- A new Modal app at [modal/media.py](modal/media.py) defines one GPU function per open model (L4, L40S or H100 as needed), a CPU worker for the hosted-API path, and a CPU render worker.
- Add an ownership line for `services/media` to [AGENTS.md](AGENTS.md).

## Phase 3A: speech-to-text bake-off (research before product)

1. **Write [docs/rfcs/009-speech-recognition.md](docs/rfcs/009-speech-recognition.md) before any test run** (allocated in [docs/rfcs/README.md](docs/rfcs/README.md)). It pre-registers the candidates, data splits, metrics, release gates and cost model, the same way calibration was handled in RFC-004.
2. **Set up keys.** Run a `Read-Host -AsSecureString` prompt in the terminal that writes `DEEPSEEK_API_KEY`, `ELEVENLABS_API_KEY` and the vendor keys into the git-ignored root `.env.local`, so no key passes through chat. Later, copy them to the Modal secret `vibechecker-media` and the M6 private `service.json`. List only the names in `.env.example`.
3. **Candidates** (shortlist from the November 2026 Open ASR Leaderboard and the AppTek accent benchmark):
   - Hosted: ElevenLabs Scribe v3, AssemblyAI STT-3.7, Gemini 3.5 Transcribe, Soniox async v6, Deepgram Nova-3, Speechmatics Enhanced, Azure (September 2026 model), DeepSeek ASR ($0.116 per hour).
   - Open: Nemotron 3.5 Transcribe, Qwen3-ASR 1.7B, Granite Speech 5.0 2B, Cohere Transcribe 03-2026, Canary-Qwen 2.5B, Parakeet TDT 0.6B v2 (the fastest), SOV-Transcribe-1 (check its licence first), and Whisper large-v3 as the baseline.
   - Run MLX ports on the M6 where they exist, with a CUDA parity check like the detector's.
4. **Data, split by speaker into dev and frozen test sets.** Keep a licence register: most corpora are non-commercial, so they are used for evaluation only and are never trained on or redistributed.
   - Chinese-accented: L2-ARCTIC Mandarin speakers, the AppTek Chinese group and EdAcc.
   - Indian-accented: NPTEL technical lectures, Svarah and the AppTek Indian group.
   - Scottish: the AppTek and EdAcc Scottish subsets.
   - Southern US: the CORAAL Atlanta, Valdosta and Princeville components.
   - General American control, plus long-form sets (NPTEL, Earnings21).
   - A prospective set of 20 to 30 consented real lectures, human-transcribed and accent-tagged. It is scored once, after the gates are frozen.
5. **Metrics:**
   - Normalised word error rate per accent slice, with speaker-clustered bootstrap 95% intervals.
   - The worst slice, and its ratio to the General American control.
   - Technical-term recall with and without the glossary.
   - Insertions over silence (hallucination) and drift across long recordings.
   - Wall-clock time for a 2-hour lecture.
   - Cost in dollars per audio hour.
6. **Cost model.** For self-hosted models, cost per hour = GPU price / (speed multiple × utilisation), plus cold-start overhead, plus DeepSeek post-processing tokens. Compute scenarios at 1k, 10k and 100k lecture-hours per month, the break-even point, and the M6's off-peak capacity.
7. **Outputs:** `eval/reports/asr-v0/report.{json,md}` plus `cost.md`. The report names a primary and a fallback that both pass the gates, and proposes quotas.

## Phase 3B: lecture transcription product

1. **Contracts.** Add [packages/contracts/src/transcription.ts](packages/contracts/src/transcription.ts) with `TranscriptionJobRequest` (object key, duration, glossary terms, options), `TranscriptionEvent` (queued, stage, progress, done, and error codes without content) and `Transcript` (segments with word timings, cleaned paragraphs, summary, notes, zh-HK text). Then run `pnpm contracts:generate`.
2. **Supabase migration:**
   - A private `lecture-audio` bucket with owner-scoped policies.
   - A `media_jobs` table holding only status, provider, engine version, audio seconds and cost.
   - A `private.transcripts` table encrypted with the existing envelope scheme from [apps/web/lib/server/envelope.ts](apps/web/lib/server/envelope.ts). Proposed default retention is 180 days, renewable, and deletable at any time; account deletion cascades.
   - An `audio_quota_usage` table, and a pgmq queue named `transcription_jobs`.
   - A pg_cron job that deletes audio right after processing, with a hard 24-hour cap.
3. **Inference routes** in [services/inference/src/vibechecker_inference/app.py](services/inference/src/vibechecker_inference/app.py): HMAC-signed `POST /v1/transcriptions`, which validates and enqueues, and `GET /v1/transcriptions/{id}/events`, which streams NDJSON progress.
4. **Worker pipeline:**
   - Voice-activity chunking, then the primary model from the bake-off with its fallback, using the glossary for term biasing.
   - DeepSeek cleanup with an alignment guard: a cleaned paragraph is accepted only if it differs from the raw text by filler words and punctuation; otherwise the raw paragraph is kept.
   - DeepSeek summary, notes and zh-HK translation.
   - Encrypt the result, then delete the audio.
   - The M6 worker checks the admission headroom used by `scheduler.py` and yields to Deep.
   - Nothing from the audio or transcript reaches logs. Add `transcriptions` to the Sentry operation allowlist in [apps/web/lib/telemetry.ts](apps/web/lib/telemetry.ts).
5. **Web app:**
   - Routes: `app/[locale]/lectures` for upload, library and transcript view, and `app/api/transcriptions` for Turnstile, quota, issuing the resumable upload URL and forwarding the job. Transcription requires sign-in.
   - Transcode in the browser to 16 kHz mono Opus with WebCodecs, falling back to ffmpeg.wasm. This brings a 3-hour lecture to roughly 30 MB.
   - Glossary: extract terms in the browser from a PDF, PPTX or text file, with a cap on the number of terms.
   - Exports: PDF with the existing `@react-pdf/renderer`, DOCX, Notion-friendly Markdown, and SRT.
   - Strings in English and zh-HK.
   - Run the Mobbin, Inspo and 21st.dev design pass, constrained to the existing tokens in [apps/web/app/globals.css](apps/web/app/globals.css).
6. **Policy:**
   - Update [docs/rfcs/006-privacy-and-retention.md](docs/rfcs/006-privacy-and-retention.md) and the English and zh-HK privacy pages. Name the chosen speech-to-text vendor and DeepSeek as processors, and DeepSeek's storage in mainland China.
   - Add guidance that students should get the lecturer's permission before recording.
7. **Verification:** `pnpm verify`; `uv run pytest` with fake providers, plus unit tests for the alignment guard; isolated-Postgres tests for policies, expiry and deletion; and Playwright e2e with test doubles. Record the results in `docs/plans/phase-3-evidence.md`.

## Phase 4: study video generator

1. **[docs/rfcs/010-narrated-study-videos.md](docs/rfcs/010-narrated-study-videos.md)** covers the storyboard primitives, renderer, text-to-speech bake-off, licences and disclosure.
2. **Storyboard contract** in [packages/contracts/src/storyboard.ts](packages/contracts/src/storyboard.ts). Each scene has narration and a visual primitive: axes, function plot, equation, labelled box, arrow, number line, bar chart, highlight or text. Videos are at most 90 seconds, in 9:16. DeepSeek generates the storyboard in JSON mode, it is validated against the schema with one repair retry, and the user can edit the narration before rendering.
3. **Renderer:** Manim Community Edition (MIT licence), with one template per primitive. LLM-written code is never executed. It runs in a Modal CPU container with LaTeX. Remotion was considered and set aside because companies above a small headcount need a paid licence.
4. **Text-to-speech bake-off:**
   - Hosted: ElevenLabs v4, v4 Turbo and Flash; Azure HD 2.5; Cartesia Sonic 3.6; Gemini TTS; DeepSeek TTS.
   - Open: Kokoro-82M, Qwen3-TTS 1.7B, VoxCPM2, Magpie TTS.
   - Excluded: F5-TTS and XTTS-v2 (non-commercial licences), VibeVoice (research use only), Chatterbox (retired), OpenAI TTS (shuts down on 6 January 2027).
   - Metrics: blind pairwise preference from student listeners, a technical-term round trip (narrate, then transcribe with the Phase 3 model), timestamp support for captions, cost per minute and latency.
   - Output: `eval/reports/tts-v0/`.
5. **Voices:** stock voices, plus original fictional characters designed with ElevenLabs Voice Design or recorded by consenting voice actors under a written licence. No imitation of copyrighted characters or real people, and a provenance register for every voice.
6. **Background clips:** a curated licensed library with licence metadata on every clip, muted, and chosen so the same clip doesn't repeat back to back.
7. **Composition with ffmpeg:**
   - Animation on the top half and the background clip on the bottom of a 1080x1920 frame.
   - Captions burned in from the text-to-speech timing data, and loudness normalised.
   - C2PA content credentials and a visible "AI-narrated" label.
   - An MP4 download behind a signed URL. No auto-posting.
8. **Web:** an `app/[locale]/videos` page where users pick a library transcript, paste text or enter a topic, edit the storyboard, and watch NDJSON render progress. Quotas come from the cost report. Record the results in `docs/plans/phase-4-evidence.md`.

## Risks to track

- Non-commercial corpus licences: evaluation use only, and get legal confirmation.
- DeepSeek's terms are accepted but must be disclosed accurately.
- Whether recording lectures is allowed at each institution.
- ElevenLabs concurrency caps by plan.
- Manim render time with LaTeX.
- Vendor prices change; the cost report must date every figure.