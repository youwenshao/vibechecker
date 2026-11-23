# Phase 4 · Study video evidence

The [narration protocol](../rfcs/008-narrated-study-videos.md) was frozen before candidate synthesis or student ratings. The [narration report](../../eval/reports/tts-v0/report.md) records the development comparison and keeps release closed.

## Storyboard and renderer

- The Zod, JSON Schema and generated Pydantic contracts reject unknown fields, arbitrary plot expressions and raw TeX. Six scenes at 15 seconds each cap the storyboard at 90 seconds. The compositor also checks the final frame count after accounting for actual narration length.
- The DeepSeek generator uses JSON mode with the source separate from the instructions. The HTTP mock returned invalid scene timing, malformed JSON and raw TeX. The generator made one repair attempt, validated the replacement and accounted for tokens on both model replies.
- The Manim CPU smoke test rendered all nine primitives, including a TeX equation and Traditional Chinese labels. FFmpeg combined two scenes with non-repeating muted backgrounds, timed captions and the visible “AI-narrated” label. The output had 240 frames at 1080 × 1920, eight seconds of H.264 and AAC, and an embedded C2PA manifest. The SDK verified the claim signature using the upstream test certificate. The certificate carries no production trust. [C2PA Python test fixtures](https://github.com/contentauth/c2pa-python/tree/v0.39.0/tests/fixtures)
- The initial background catalog consists of three original procedural graphics. Each catalog entry records provenance, permitted use, attribution, duration and the generated file's SHA-256. No externally sourced clips or voice imitations were used.

The initial smoke narration used eSpeak NG on local CPU with one cue per scene. The subsequent English development comparison measures technical-term recovery with provisional Parakeet, native timing coverage and synthesis cost and latency. Student preferences, human caption anchors, worker cost at production volume and production credential trust remain open.

## Editor, queue and download

- The bilingual editor accepts a topic, pasted text, or a completed transcript belonging to the signed-in account. The server uses the lecture summary and up to 36,000 characters of combined source. Users can edit each scene's narration before submitting it to render.
- The signed CPU ingress reserves draft quota before calling DeepSeek. Only a draft identifier, owner and creation time are stored as its receipt. Render admission atomically reserves separate quota and stores an encrypted storyboard envelope in PGMQ. A 90-second visibility lease is renewed every 20 seconds. It fences updates and publishes only the object for the current attempt. The request envelope is removed when the job reaches a terminal state.
- The worker uploads to a private MP4 bucket under an attempt-specific key. Owners receive links valid for at most 120 seconds. Results expire after 30 days. Deleting a video removes the row and attempts immediate Storage deletion. The scheduled sweep removes expired or orphaned objects, including outputs from a lost lease or deleted account.
- Isolated Supabase Postgres 17 passed the migration suite and 34 new pgTAP assertions, including quota, idempotence, encryption, lease fencing, unsigned Storage denial and account cascade. Two concurrent draft reservations with one remaining slot returned one reservation and one quota refusal.
- A network-isolated local CPU run used the real worker, Manim, FFmpeg and a test C2PA certificate with HTTP doubles for the queue and Storage. It decrypted a lease, produced all five NDJSON stages, uploaded the signed eight-second file to the current attempt's key and finished with the measured duration. The SDK verified the uploaded file's claim signature.
- All 22 Playwright tests passed with two workers. They cover saved-lecture ownership, editing and rendering, NDJSON progress, signed MP4 download, deletion, and a narrow zh-HK viewport. The editor and library use test backends in the browser suite. The Linux Python suite passed 135 tests with one MLX skip, including five narration evaluation tests.
- A local Chromium session decoded normalized speech clips and exported a 12-row CSV from the blind form using test ratings. The analysis unit test covers ties, both presentation orders, aggregate confidence intervals and duplicate detection. The student study has no participant responses yet.
- The benchmark froze four caption anchors for each of the 12 held-out scripts. The scorer verifies both inventories and distinguishes absent phrases, unreviewed labels, missing estimates and invalid or out-of-order timing. A fixture verified aggregate coverage and millisecond-error statistics. Human timing measurements are pending. [Anchor inventory and scoring procedure](../../eval/tts/README.md#held-out-caption-anchors)

## Production admission

Both release reports are required. The RFC-008 report must identify the eligible RFC-007 report version and its selected recognition model, a supported stock voice configuration with passed evidence and the evaluated locales, and report-derived monthly draft and render limits. The checked-in reports keep admission closed.

The CPU ingress and worker definitions are in [modal/study.py](../../modal/study.py). The web runtime uses its CPU endpoint through STUDY_INFERENCE_URL. The current implementation supports George with Eleven v4 REST dialogue and Flash v2.5 REST speech. A different bake-off winner needs a serving adapter and its provenance recorded before admission can open.

- VibeChecker's Supabase URL, service credential and 32-byte MEDIA_KEK go in the study storage secret. The web runtime needs the matching media key and its existing Supabase configuration. The cleanup job uses the existing media Storage credentials in Supabase Vault.
- The study inference secret supplies INFERENCE_HMAC_SECRET and DEEPSEEK_API_KEY. Use the same HMAC key for the web and CPU ingress. Configure the existing Turnstile widget and verifier for the study_videos_check action.
- The render secret supplies ELEVENLABS_API_KEY, STUDY_C2PA_KEY_PEM, STUDY_C2PA_CERT_CHAIN_PEM and optional STUDY_C2PA_TIMESTAMP_URL. Production credentials must chain to the intended trust list. The background asset catalog is assembled in the rendering image.
- STUDY_MODAL_ENABLE=1 requires local copies of both passing reports at STUDY_RELEASE_REPORT and MEDIA_RELEASE_REPORT. It embeds those reports and opts into the scheduled dispatcher. Worker reads are tied to the exact report used for admission. Local Modal configuration checks rejected the checked-in reports and accepted matching synthetic reports. No Modal deployment or live hosted render has been run.
