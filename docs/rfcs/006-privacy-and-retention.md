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

## Planned lecture processing

Students should get the lecturer's permission to record and upload and follow their institution's rules. The planned signed-in upload sends audio to the speech-recognition processor named at launch. It sends transcript text to the DeepSeek Open Platform for cleanup and any requested summary, study notes and Traditional Chinese translation.

DeepSeek's Open Platform policy describes personal information storage in mainland China. Its policy says it may use encrypted and de-identified inputs and outputs to train or improve its systems unless a written agreement specifies otherwise. No zero-retention promise applies to the integration under evaluation. [DeepSeek Open Platform privacy policy](https://cdn.deepseek.com/policies/zh-CN/deepseek-open-platform-privacy-policy.html)

The design deletes VibeChecker's audio copy as soon as processing finishes, with a 24-hour limit. Encrypted lecture transcripts have a proposed renewable 180-day lifetime and may be deleted by the owner. Account deletion cascades to saved transcripts. Before uploads are enabled, publish the selected speech processor, any separate processor retention, and the final settings on both localized privacy pages.
