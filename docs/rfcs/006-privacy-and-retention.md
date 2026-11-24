# RFC-006 · Privacy and retention

Submitting an essay authorizes in-memory scoring. IndexedDB holds the text on the submitting device for up to 30 days and clears stale entries when accessed. The server stores a result with numeric signals, sentence offsets and flags. An anonymous result has a single-use claim secret. The server stores its keyed hash and consumes it atomically when a verified user claims the result.

Saving the essay on the server requires a signed-in account and an explicit choice on that submission. Each essay has a random AES-256-GCM data key. The web server wraps the key under the separate environment-held key and authenticates the owner and check ID on both encryption operations. Database reads enforce ownership and expiry. Deleting the check or account cascades to the encrypted copy.

| Record | Lifetime | Enforcement |
| --- | --- | --- |
| Result, encrypted essay and result cache | 30 days | Expiry filters and scheduled database cleanup |
| Daily quota usage and de-identified feature rows | 7 days | Scheduled database cleanup |
| Numerical feature archives | 12 calendar months | Nightly R2 export and prune |
| Encrypted database backups | 14 days | Nightly prune and bucket expiry rule |

The feature archive contains the mode, engine version and numeric signal values. Application telemetry rebuilds errors from an allowlist of operation and category names. The privacy pages in English and zh-HK explain processors, transfers, retention and access and correction requests. [Schema and policies](../../supabase/migrations/20261122011808_phase_two_accounts.sql) · [Operations and verification](../plans/phase-2-evidence.md)

## Lecture processing

Students should get the lecturer's permission to record and upload and follow their institution's rules. Upload requires sign-in and an explicit permission confirmation. The browser converts the recording to Opus locally and uploads it directly to private Supabase Storage with a token bound to the owner's object. The browser extracts glossary suggestions locally and sends only the approved terms. Speech recognition runs with the pair named in the eligible release report. Both privacy pages and the upload confirmation name that configured pair. Transcript text goes to the DeepSeek Open Platform for cleanup and any requested summary, notes and Traditional Chinese translation.

DeepSeek's Open Platform policy describes personal information storage in mainland China. Its policy says it may use encrypted and de-identified inputs and outputs to train or improve its systems unless a written agreement specifies otherwise. No zero-retention promise applies to the integration under evaluation. [DeepSeek Open Platform privacy policy](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html)

The worker requests audio deletion as soon as processing finishes. A scheduled sweep covers abandoned uploads and deletion retries within the 24-hour retention window. Transcripts, notes and translations share an encrypted envelope with a renewable 180-day lifetime. Lecture and account deletion cascade to the envelope. Job progress streams contain only identifiers, stages, counters and fixed error codes. PDF, DOCX, Markdown and SRT downloads are generated in the owner's browser.

The web runtime enables new uploads only when the signed inference capability endpoint confirms release eligibility. Before enabling that capability, confirm the final vendors' account settings and publish the applicable processor retention terms on both localized privacy pages.

## Study video processing

The video editor sends the chosen topic or source excerpt to DeepSeek to draft a storyboard. The draft is returned to the browser for review. The draft quota receipt keeps only an account ID, an opaque request ID and a timestamp. The editor names the selected narration processor and asks for a separate confirmation before rendering. ElevenLabs receives the reviewed narration when selected. Kokoro synthesizes it in the render worker on Modal when selected. The signed request and encrypted queue envelope bind the processor shown to the user. A processor change requires a fresh confirmation before a render can be queued. The worker keeps intermediate files in its temporary directory and uses only fixed codes and counters in progress events.

The MP4 has a private 30-day lifetime and a short-lived signed download link. Deletion removes the library row and requests Storage deletion. The scheduled Storage sweep cleans up expired and orphaned outputs. Account deletion cascades to study-video metadata, draft receipts and quota records.
