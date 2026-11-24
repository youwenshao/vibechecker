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

The separate Cantonese development check submitted 116 authored characters across three Eleven v4 calls and used 46 included credits. The two-CPU replay reused the captured audio and timing. It made zero additional synthesis calls. [Cantonese development measurements](report.md#cantonese-serving-development-check)

The quota calculation also needs storyboard generation and repair, billable narration failures and retries, forced alignment where required, CPU rendering and cold starts, credential signing, private storage and download egress. Use the [eligible voice](../../../docs/rfcs/008-narrated-study-videos.md) and representative workload measurements to set that budget.

## Local render replay

The 24 November 2026 batch replays checksum-verified original narration and captions from the four held-out candidates. It runs the encrypted-job worker, Manim, FFmpeg and C2PA signing on the same Intel Core Ultra 7 258V host, capped at two CPUs and 4 GiB with one job in flight. The three fixtures span one, three and six scenes and cover all nine visual primitives. Queue and storage operations run against local doubles. Video signatures and asset hashes are checked after timing. [Reproduction](../../tts/README.md#measure-local-render-workload)

Modal listed CPU at $0.0000131 per physical core-second and memory at $0.00000222 per GiB-second on 24 November 2026. Applying the configured request of two physical cores and 4 GiB to local worker wall time gives an active-compute illustration at $0.00003508 per second. The local Docker cap is a quota of two logical CPU equivalents. Modal bills the higher of requested and actual resource use and includes startup and container scale-down time. The illustration covers the render worker's active CPU and memory component. Live hosted synthesis, queue and upload latency, startup, idle retention, usage charges and billed failure rates remain separate inputs. [Modal price list](https://modal.com/pricing) · [Resource billing](https://modal.com/docs/guide/resources)

| Fixture | Output length (s) | Worker wall time (s) | CPU time (s) | Output (MB) | Active compute at median wall time (USD) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Short, one scene | 8.934–9.900 | 3.825–5.955 | 7.322–9.928 | 0.713–0.934 | $0.000144 |
| Standard, three scenes | 30.000 | 13.314–13.429 | 25.211–25.433 | 2.435–2.563 | $0.000469 |
| Long, six scenes | 84.000 | 35.952–36.330 | 70.296–71.101 | 6.350–6.670 | $0.001268 |

Each range covers one replay per candidate. The 12 successful outputs total 494.434 seconds and 39,266,689 bytes. The missing-caption control stopped during animation after 3.161 seconds of wall time and 5.519 seconds of CPU time, with no upload. Counting that attempt, the batch used 219.249 worker seconds, or 26.6 worker seconds per rendered minute. At the illustrated rates, that is about $0.00093 of active compute per rendered minute for this batch. [Raw measurements](render-replay.json)

At these observed sizes, 1,000 retained standard exports would occupy 2.435–2.563 GB if their file sizes stay within the measured range. One full download of each would transfer the same number of bytes. Production storage and egress charges depend on retained volume, download frequency and the project's billing terms.

A second network-isolated replay used a private test trust anchor and verified every embedded credential before upload. The 12 successful jobs rendered the same 494.434 video seconds. The signing stage, including the new verification, took 0.073–0.256 seconds per successful job. A render with an untrusted test chain consumed 5.204 worker seconds and saved no file. The missing-caption control also stopped before upload. Other local tests shared the host during the replay. These measurements leave production signing, timestamping, and worker charges open. [Credential verification measurements](render-credential-verification.json)

## Concurrent local render workers

The matched local trial ran one batch alone and two batches concurrently on the same Docker host. Each batch used the same locked 12 renders, the two failure controls, the same image and a limit of two logical CPU equivalents and 4 GiB per container. The second concurrent batch started with the standard fixture group. Both concurrent workers spent 307.83 seconds in overlapping attempts. All 36 successful outputs passed the format, signature and media-hash checks. The six controls stopped before upload. [Measured batches and input hashes](render-concurrency.json) · [Reproduction](../../tts/README.md#measure-local-render-workload)

| Measure | One worker | Two workers |
| --- | ---: | ---: |
| Successful renders | 12 | 24 |
| Elapsed batch time | 280.11 s | 316.36 s |
| Successful renders per host hour during the batch | 154.2 | 273.1 |
| Median wall time for an 84-second render | 44.98 s | 49.27 s |
| Attempt seconds per successful rendered minute, including controls | 33.18 | 37.49 |
| Illustrated active compute per rendered minute at Modal request rates | $0.00116 | $0.00132 |

Two workers delivered 1.77× the local batch throughput. The illustration applies the listed request rates to the sum of active attempt times across the containers, including the deliberate failures. The local runs incurred no provider charges. At measurement time, the scheduler submitted at most one render per minute. The updated dispatcher uses up to both worker slots, accounts for running and waiting inputs, and submits only for visible queue messages. When enabled, the one-minute cadence gives it a nominal ceiling of 120 submissions per hour if both slots are free each time. Measure sustained capacity through the deployed dispatcher and use observed charges for the release budget. [Modal prices](https://modal.com/pricing) · [Schedule semantics](https://modal.com/docs/guide/cron) · [Dispatcher](../../../modal/study.py)

## Monthly allowances

Measure draft and render workloads separately. For renders, record concurrency, successful video duration and total wall time across attempts. Sum recurring charges for every attempt, including retries and billable failures. Record the worker, storage, signing and download charges attributable to the workload and any allocated recurring fixed costs. Report introductory or promotional credits separately from recurring cost.

Divide each batch's cost by its successful jobs and round up to a whole USD micro. Divide the approved monthly budget by that cost and round down to obtain the budget allowance. Cap it by the measured monthly attempt capacity at the recorded workload and concurrency. If the measured recurring cost is zero, use the measured capacity directly. Divide the capped allowance by the planned number of covered members and round down. Draft and render admission each count attempts against their per-member monthly limit. The render comparison also records recurring cost and total attempt wall time per successful rendered minute. [Operations inputs](../../tts/README.md#assemble-a-release-report)
