# Narration cost model · tts-v0

On 24 November 2026, two executions used an account with included credits and usage extension disabled. The provider reported 46 credits for Eleven v4 and 23 for Flash v2.5. There were no new subscriptions or Modal GPU runs.

| Configuration | Narrated MP3 | Listed API rate | Illustrative cost per narrated minute |
| --- | ---: | ---: | ---: |
| Eleven v4 | 7.967 s | $0.08 per 1,000 input characters | $0.0687 |
| Flash v2.5 | 7.706 s | $0.04 per 1,000 input characters | $0.0355 |

The illustration multiplies the 114-character input by the listed rate and divides by the MP3 duration in minutes. These are one-script estimates in USD. Subscription minimums and unused credits change effective cost. The CLI measured MP3 duration with FFprobe. [ElevenLabs API pricing, checked 24 November 2026](https://elevenlabs.io/pricing/api) · [Probe observations](report.md)

Production cost also includes DeepSeek storyboard generation and repairs, narration failures and retries, alignment where required, billed CPU render and cold-start time, credential signing, private storage and download egress. Measure these on a representative workload with the selected voice before assigning a monthly quota.
