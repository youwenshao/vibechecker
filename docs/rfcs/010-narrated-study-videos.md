# RFC 010: Narrated Study Videos, Deterministic Primitives, and TTS Bake-Off

- **Status:** Proposed (Pre-registered architecture & evaluation design)
- **Plan Link:** [Lecture transcription and study videos plan](../../.cursor/plans/lecture_transcription_and_study_videos_0934d128.plan.md)
- **Privacy Counterpart:** [RFC 006: Privacy and Retention](006-privacy-and-retention.md)

## 1. Objective & Design Principle

Research and student study habits show short vertical (9:16) visual explanations improve recall during high-load exam revision when mathematical precision and distraction are balanced. VibeChecker enforces two strict engineering boundaries for the **Obsidian Study Forge**:

1. **No arbitrary LLM code execution:** Language models emit structured JSON storyboards adhering to typed visual primitives (`equation`, `axes`, `labelled_box`, `number_line`, `bar_chart`, `text`), never executable Python/JavaScript.
2. **Transparent synthetic-media labeling:** Every exported video displays a permanent `"AI-assisted study clip · vibechecker.io"` disclosure band and carries provenance metadata (C2PA in the hosted ffmpeg pipeline).

## 2. Two-Tier Rendering Model

- **Tier A — Browser-Native 9:16 Video Forge (`apps/web/lib/video-forge.ts`):**
  - Runs 100% locally in the user's browser on an Obsidian (`#111110`) + Chartreuse (`#D8FF3E`) 540×960 `<canvas>` via `captureStream(24)` and `MediaRecorder` (`video/webm`).
  - Supports inline live editing of visual formulas, top/bottom karaoke caption pills, narration script cues (plus local `speechSynthesis` audition), and zero-upload `.webm` + `.srt` export.
- **Tier B — Hosted Manim CE + TTS Render Pipeline (Modal CPU Worker):**
  - Renders 1080×1920 frames via parameterized MIT-licensed Manim Community Edition templates on the top half and muted licensed background loops on the bottom half, muxed with normalized TTS audio, burned-in word-timestamp captions, and C2PA manifests.

## 3. Text-to-Speech (TTS) Bake-Off (`eval/reports/tts-v0`)

Before shipping hosted narration, candidates compete under `vibechecker_eval.tts`:
- **Hosted Shortlist:** ElevenLabs v4 / Flash, Azure HD 2.5, Cartesia Sonic 3.6, Gemini TTS, DeepSeek TTS.
- **Open-Weight Shortlist:** Kokoro-82M, Qwen3-TTS 1.7B, VoxCPM2, Magpie TTS (excluding non-commercial or retired licenses).
- **Metrics:** Blind pairwise naturalness rating from student listeners, technical-term round-trip accuracy (synthesized speech re-scored by the RFC-009 ASR primary), timestamp alignment precision for karaoke captions, latency, and cost per generated minute.

## 4. Voice Provenance & Background Media Licensing

- **No Unauthorized Voice Cloning:** Only platform stock voices or original synthetic characters built with written contributor consent/provenance ledger entries are permitted. Cloning lecturer, celebrity, or uploaded voices is strictly prohibited.
- **Licensed Clip Rotation:** Background visual loops carry explicit licence records and clip-rotation guards to avoid jarring back-to-back repetition.
- **No Auto-Posting:** Exported clips download strictly behind signed owner-scoped URLs or locally on-device; the platform never auto-publishes to social feeds.
