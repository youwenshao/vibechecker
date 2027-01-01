# RFC 009: Speech Recognition Bake-Off, Audio Ingestion, and Release Gates

- **Status:** Proposed (Pre-registered evaluation design)
- **Plan Link:** [Lecture transcription and study videos plan](../../.cursor/plans/lecture_transcription_and_study_videos_0934d128.plan.md)
- **Privacy Counterpart:** [RFC 006: Privacy and Retention](006-privacy-and-retention.md)

## 1. Objective & Scope

University lectures in Hong Kong and international classrooms exhibit high accent diversity (Cantonese/Mandarin-accented English, Indian-accented English, Scottish, Southern US, code-switched technical terminology) alongside room reverberation and long-form recording lengths (1–3 hours). Before committing to hosted ASR vendor lock-in or GPU fleet provisioning, VibeChecker pre-registers a deterministic speech-to-text (STT) bake-off and held-out cost model.

Current web MVP (`apps/web/components/LecturePreview.tsx`) exposes:
1. Live stateless transcript cleanup, key takeaways, bilingual `zh-HK` glossary extraction, and `.md`/`.srt` exports over `/api/lecture-studio`.
2. Client-side local audio inspection (duration + estimated 16 kHz Opus payload size) without uploading raw audio until the hosted ASR pipeline passes all gates below.

## 2. Candidate Systems (Pre-Registered Shortlist)

- **Hosted API Candidates:** ElevenLabs Scribe v3, AssemblyAI STT-3.7, Gemini 3.5 Transcribe, Soniox async v6, Deepgram Nova-3, Speechmatics Enhanced, Azure Speech, DeepSeek ASR.
- **Self-Hosted / Open-Weight Candidates (Modal L4/L40S/H100 & M6 MLX off-peak):** Nemotron 3.5 Transcribe, Qwen3-ASR 1.7B, Granite Speech 5.0 2B, Cohere Transcribe 03-2026, Canary-Qwen 2.5B, Parakeet TDT 0.6B v2, Whisper large-v3 (baseline).
- **MLX Parity Rule:** Any model deployed on Apple Metal (`M6`) must match its Modal CUDA baseline within pre-registered normalized WER bounds on the validation slice.

## 3. Evaluation Splits & Licence Hygiene

Evaluation corpora are split **strictly by speaker** into `dev` (prompt/glossary tuning) and `frozen_test` (evaluated once at gate lock). Non-commercial corpora carry an explicit licence register and are never used for weight training or redistributed:

1. **Chinese / Hong Kong Accented English:** L2-ARCTIC Mandarin subset, AppTek Chinese cohort, EdAcc.
2. **Indian Accented English:** NPTEL technical lectures, Svarah, AppTek Indian cohort.
3. **Scottish & Regional Varieties:** EdAcc Scottish & CORAAL (Atlanta, Valdosta, Princeville).
4. **General American Control & Long-Form Drift:** Long-form NPTEL + Earnings21 (1–2 hour recordings).
5. **Prospective Consented Classroom Set:** 20–30 consented university lectures, human-transcribed and accent-tagged, scored once after gates freeze.

## 4. Metrics & Release Gates

Each candidate outputs normalized text evaluated in `eval` (`vibechecker_eval.asr`):
- **Normalized WER per accent slice** with speaker-clustered 95% bootstrap confidence intervals.
- **Worst-slice discrepancy ratio:** $\max_g \text{WER}_g / \text{WER}_{\text{General American}}$.
- **Technical glossary recall:** Entity F1 / recall with vs. without course glossary biasing terms.
- **Silence hallucination rate:** Spurious insertions over VAD-detected silence segments.
- **Long-form wall-clock latency & cost model:** Scenarios at 1k, 10k, and 100k lecture-hours/month plus M6 off-peak headroom.

No model reaches production until both a primary and fallback pass every gate in the frozen `eval/reports/asr-v0` report.

## 5. Architecture & Privacy Constraints

- **Browser Transcoding:** Audio files are transcoded client-side to 16 kHz mono Opus (WebCodecs with ffmpeg.wasm fallback) before resumable upload, keeping a 3-hour lecture near ~30 MB.
- **Worker Yield Policy:** When deployed on the local `M6`, the ASR worker queries `scheduler.py` headroom and yields immediately to interactive Deep writing-check traffic.
- **Alignment Guard on Post-Processing:** LLM transcript cleanup keeps a paragraph only when edits are strictly bounded to filler removal, casing, and punctuation; any substantive rewrite falls back to raw STT output.
- **Ephemeral Audio Retention & Consent:** Raw audio objects in `lecture-audio` are deleted immediately after worker completion with a hard 24-hour `pg_cron` sweep ceiling. UI copy requires students to confirm institutional/lecturer permission before recording.
