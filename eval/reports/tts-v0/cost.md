# Narration cost model · tts-v0

The 24 November 2026 development comparison submitted 1,488 characters per hosted configuration at concurrency one. The existing ElevenLabs account had included credits and usage extension disabled. The runs used no new subscription or Modal GPU time.

| Hosted configuration | Narration | Credits on responses | Listed rate per 1,000 characters | At list rate for 12 scripts | At list rate per narrated minute |
| --- | ---: | ---: | ---: | ---: | ---: |
| Eleven v4 | 107.36 s | 595 | $0.08 | $0.11904 | $0.0665 |
| Eleven v4 Turbo, synchronized alignment | 108.20 s | Unavailable | $0.04 | $0.05952 | $0.0330 |
| Eleven Flash v2.5 | 98.41 s | 297 | $0.04 | $0.05952 | $0.0363 |

The illustrations use published rates in USD and the normalized audio duration. Account minimums, unused credits and retries can change effective cost. Turbo supplied no per-request credit headers. Twelve separate unsynchronized Turbo diagnostic requests also used the included allowance. Two earlier one-script probes reported 46 credits for v4 and 23 for Flash. [ElevenLabs API pricing](https://elevenlabs.io/pricing/api) · [Synthesis measurements and diagnostics](report.md)

The local runs used an existing Intel Core Ultra 7 258V host with a four-CPU cap per container. They incurred zero vendor charges. Kokoro loaded once before its timed calls. Magpie, Qwen3 and VoxCPM2 started a new local process per script, including model load. The Qwen3 and VoxCPM2 runs overlapped on the same host and loaded their weights from Windows-mounted paths. Converting the elapsed times into recurring cost still requires steady-state concurrency, utilization, warm-start and billed worker or electricity measurements. [Latency observations](report.md)

The held-out run submitted 1,482 characters per hosted arm. The REST responses reported 592 credits for Eleven v4 and 298 for Eleven Flash. The Turbo stream supplied no per-request credit count. All 36 hosted calls completed on their first attempt within the existing allowance. Kokoro synthesized the same scripts on the existing CPU host without network access. [Held-out observations](report.md#held-out-synthesis-and-review-preparation--24-november-2026)

The quota calculation also needs storyboard generation and repair, billable narration failures and retries, forced alignment where required, CPU rendering and cold starts, credential signing, private storage and download egress. Use the [eligible voice](../../../docs/rfcs/008-narrated-study-videos.md) and representative workload measurements to set that budget.

## Monthly allowances

Measure draft and render workloads separately. For renders, record concurrency, successful video duration and total wall time across attempts. Sum recurring charges for every attempt, including retries and billable failures. Record the worker, storage, signing and download charges attributable to the workload and any allocated recurring fixed costs. Report introductory or promotional credits separately from recurring cost.

Divide each batch's cost by its successful jobs and round up to a whole USD micro. Divide the approved monthly budget by that cost and round down to obtain the budget allowance. Cap it by the measured monthly attempt capacity at the recorded workload and concurrency. If the measured recurring cost is zero, use the measured capacity directly. Divide the capped allowance by the planned number of covered members and round down. Draft and render admission each count attempts against their per-member monthly limit. The render comparison also records recurring cost and total attempt wall time per successful rendered minute. [Operations inputs](../../tts/README.md#assemble-a-release-report)
