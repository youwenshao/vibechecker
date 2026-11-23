# Phase 4 · Study video evidence

The [narration protocol](../rfcs/008-narrated-study-videos.md) is frozen before candidate synthesis or student ratings. The [initial narration report](../../eval/reports/tts-v0/report.md) records missing evidence and keeps release closed.

## Storyboard and renderer

- The Zod, JSON Schema and generated Pydantic contracts reject unknown fields, arbitrary plot expressions and raw TeX. Six scenes at 15 seconds each cap the storyboard at 90 seconds. The compositor also checks the final frame count after accounting for actual narration length.
- The DeepSeek generator uses JSON mode with the source separate from the instructions. The HTTP mock returned invalid scene timing, malformed JSON and raw TeX. The generator made one repair attempt, validated the replacement and accounted for tokens on both model replies.
- The Manim CPU smoke test rendered all nine primitives, including a TeX equation and Traditional Chinese labels. FFmpeg combined two scenes with non-repeating muted backgrounds, timed captions and the visible “AI-narrated” label. The output had 240 frames at 1080 × 1920, eight seconds of H.264 and AAC, and an embedded C2PA manifest. The SDK verified the claim signature using the upstream test certificate. The certificate carries no production trust. [C2PA Python test fixtures](https://github.com/contentauth/c2pa-python/tree/v0.39.0/tests/fixtures)
- The initial background catalog consists of three original procedural graphics. Each catalog entry records provenance, permitted use, attribution, duration and the generated file's SHA-256. No externally sourced clips or voice imitations were used.

The smoke narration used eSpeak NG on local CPU with one cue per scene. That verifies media composition and signing. Candidate models' timing quality, student preference, technical-term recovery, recurring costs, and production credential trust remain unverified. Modal worker and queue integration and the bilingual video editor are still pending.
