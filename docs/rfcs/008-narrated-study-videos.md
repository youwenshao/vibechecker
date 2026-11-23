# RFC 008 · Narrated study videos

Pre-registered on 24 November 2026, before synthesizing or rating narration candidates. The goal is a short, shareable explanation for a student who supplies a topic, source text or a lecture they own. They review and can edit every narration line before requesting a render.

## Storyboard and render

The versioned [storyboard contract](../../packages/contracts/src/storyboard.ts) has one to six scenes of four to fifteen seconds each. A scene has narration and one visual selected from axes, a function plot, an equation, a labelled box, an arrow, a number line, a bar chart, a highlight or text. Plot functions use fixed families and bounded coefficients. DeepSeek generates the JSON. A response outside the contract gets one repair attempt. The user sees the storyboard before any rendering or voice synthesis.

Manim Community Edition renders the validated visual choices in a CPU container. Templates are repository code. User, transcript and model text are data. Plain labels have no Pango markup. Equations use a restricted math alphabet. Any TeX used by a template is fixed or emitted from an explicit symbol mapping. Do not pass arbitrary expressions to an evaluator, TeX commands to a renderer, or user-supplied filenames or URLs to FFmpeg. [Manim Community documentation and licence](https://docs.manim.community/en/stable/)

A final video is 1080 × 1920. The top half shows the explanation and the bottom half shows a muted background from the approved asset register. Choose backgrounds without immediate repeats. Use measured narration durations to set scene timing within the 90-second limit. Report an overlong script to the editor so the student can shorten it. Burn captions from aligned narration and normalize loudness. Show a visible “AI-narrated” label. Sign the finished file with a C2PA content credential that identifies synthetic narration without publishing the source text or voice actor identity. Return an MP4 through an owner-authorized, time-limited URL.

## Narration evaluation

Compare the ElevenLabs v4, v4 Turbo and Flash, Azure HD 2.5, Cartesia Sonic 3.6, Gemini TTS and DeepSeek TTS APIs with Kokoro-82M, Qwen3-TTS 1.7B, VoxCPM2 and Magpie TTS. Record the actual API model IDs and regions, open weights and revisions, stock voice IDs, settings, licenses and dates before synthesis. An API alias is insufficient when the vendor can identify its revision. Record any candidate that lacks a supported stock voice, approved rights or availability in the authorized budget. Keep comparisons below the approved free-tier allowance. Promotion credits and recurring cost are reported separately.

Exclude F5-TTS, XTTS-v2, VibeVoice, Chatterbox and OpenAI TTS as specified in the project plan. Check model and voice licenses for every open candidate selected for tests, including separately distributed weights and speaker assets.

1. Freeze an original script bank before comparing candidates. Include short examples from mathematics, computer science and natural sciences, with numerals, acronyms, names and multiword technical terms. Keep development and held-out scripts grouped by concept. Use the same scripts, audio level and playback conditions for each candidate.
2. Compare randomly ordered A/B pairs with student listeners. Use opaque IDs so the rater cannot infer vendor, model or price. Allow a tie, collect preference and a simple clarity rating, and report pair counts and uncertainty by listener and script. Use consenting study participants and retain aggregate ratings in the report.
3. Measure exact normalized technical-term recall after transcribing the generated narration with the locked Phase 3 recognizer. Count recovery of spoken numbers against a frozen acceptable-spellings list. Use a provisional development recognizer only for pipeline checks while Phase 3 remains gated. Label those results development-only.
4. Measure native or forced-alignment timing coverage and available precision. Include forced alignment in the serving configuration and its costs when used. Review held-out caption timings on named anchor words against human timing labels. Report the rate of missing or nonmonotonic timing, and actual time and cost per rendered minute at measured concurrency.
5. Choose the eligible voice using held-out listener preference, then technical-term recall, supported caption timings, measured cost and measured latency. Eligibility requires a usable rights record, complete held-out observations and a measured operational budget. Derive quotas from measured TTS, storyboard, render, storage and egress costs, including billable failures. The release report names the selected voice and exact model and records missing evidence.

Publish aggregate results and the cost model in [eval/reports/tts-v0](../../eval/reports/tts-v0). Keep per-listener and per-item material outside version control. Initial technical smoke runs may use original text and existing credits with no production effect.

The English Kokoro serving configuration uses the pinned v1.0 INT8 checkpoint, the `af_heart` stock voice and kokoro-onnx 0.6.1 with two ONNX CPU threads. Caption edges use the native phoneme timings. The aligner requires the complete spoken phoneme sequence to agree with the supplied text, then matches each text boundary to an exact prefix or suffix. It refuses inconsistent or ambiguous timing. Use the serving configuration for the held-out audio, caption and cost comparisons.

## Voice and background rights

Only stock voices with documented use rights, original fictional voices designed with a permitted service, or original characters licensed in writing by consenting voice actors are eligible. Users cannot submit a voice, request an imitation of a real person or copyrighted character, or upload a voiceprint. Record each voice's source, provider, consent or stock terms, allowed use and lifecycle.

Each curated background needs a provenance entry with its source, license and permitted use, required attribution, duration and file digest. Track recognizable people, logos and incidental rights separately. Use approved files already present in the render container or worker asset storage. The product provides an owner-only download.
