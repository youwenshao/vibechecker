# ASR v0 · Preliminary cost model

Public list rates checked 24 November 2026. This report uses USD and marks pricing projections separately from the release scorecard. The label “per audio hour” refers to audio submitted for recognition, including any provider-specific billing increments.

| Candidate | Plain ASR per hour | ASR with keyterms per hour | Source |
|---|---:|---:|---|
| ElevenLabs Scribe v3 | $0.20 | $0.25 | [ElevenLabs API prices](https://elevenlabs.io/pricing/api) |
| AssemblyAI STT-3.7 | $0.21 | $0.26 | [AssemblyAI prompting and prices](https://www.assemblyai.com/blog/speech-to-text-prompting-assemblyai-universal-3-pro) |
| Gemini 3.5 Transcribe | Estimated $0.30 | Estimated $0.30 | [Gemini unary transcription pricing](https://aistudio.google.com/docs/models/gemini-3.5-transcribe#pricing-gemini-3.5-transcribe) |
| Speechmatics Enhanced batch | $0.38 | $0.38 | [Speechmatics self-serve pricing and feature list](https://www.speechmatics.com/pricing) |
| DeepSeek ASR | $0.116 | Unavailable | [DeepSeek API prices](https://api-docs.deepseek.com/quick_start/pricing/) |

DeepSeek lists a limited-time $0.058 per audio hour. Use $0.116 for steady-state modeling. Provider contracts, plan minimums and included capacity can change effective billed rates.

The DeepSeek Flash post-processing inputs are $0.30 per million uncached and $0.006 per million cached input tokens at peak, and $1.20 per million output tokens. Off-peak rates are half. Use the billing period and measured usage of cleanup, summary and translation requests. [DeepSeek API prices](https://api-docs.deepseek.com/quick_start/pricing/)

### Hosted variable spend before post-processing

| Monthly submitted hours | Scribe v3 with keyterms | STT-3.7 with keyterms | Speechmatics Enhanced with vocabulary | DeepSeek ASR plain |
|---|---:|---:|---:|---:|
| 1,000 | $250 | $260 | $380 | $116 |
| 10,000 | $2,500 | $2,600 | $3,800 | $1,160 |
| 100,000 | $25,000 | $26,000 | $38,000 | $11,600 |

The table assumes one submitted hour per lecture hour. Effective cost per lecture hour uses the observed ratio of billed recognition seconds to lecture seconds, including failed billable attempts, query rounding, retries and glossary use. Add DeepSeek post-processing, storage, egress and plan fees. The DeepSeek plain column covers cost comparison only since DeepSeek's published ASR endpoint lacks glossary bias and word timing.

Speechmatics lists custom vocabulary as included and bills by the second. The authenticated usage endpoint reports durations and job counts. The account's spendable credit balance was unavailable through that endpoint. No live recognition usage or invoice data was collected. [Pricing and credits](https://www.speechmatics.com/pricing) · [Usage reporting fields](https://docs.speechmatics.com/api-ref/batch/get-usage-statistics)

Google bills unary transcription by audio input tokens and text output tokens. Its blended estimate assumes 25 audio tokens per second and 175 text tokens per minute. At that estimate, one recognition pass at 1,000, 10,000 and 100,000 submitted hours would cost $300, $3,000 and $30,000. Timing and glossary requests use separate modes and their output token counts can differ. No live usage was measured. Free-tier terms allow product improvement use. [Google pricing and feature support](https://aistudio.google.com/docs/models/gemini-3.5-transcribe#pricing-gemini-3.5-transcribe)

### Self-hosted cost and capacity

| Modal GPU | List USD per active GPU hour |
|---|---:|
| L4 | $0.7992 |
| L40S | $1.9512 |
| H100 | $3.9492 |

GPU prices are per second in the [Modal rate card](https://modal.com/pricing). Hourly values multiply the published rates by 3,600. For each serving configuration, use the following cost model.

    gpu_rate = gpu_usd_per_hour / (audio_hours_per_active_gpu_hour * productive_utilization)
    cold_start_rate = billed_startup_cost_usd / completed_lecture_hours
    llm_rate = sum(tokens_per_lecture_hour * price_usd_per_million / 1_000_000)
    monthly_cost = monthly_fixed_usd + volume * (gpu_rate + cold_start_rate + llm_rate + storage_and_egress_rate)

Account for CPU, memory and startup charges using the actual Modal billing breakdown. Derive the low, expected and high utilization scenarios from comparable workload trials. As an illustration, L4 needs a speed × utilization product above 3.20 to undercut Scribe v3 with keyterms on GPU charges alone. At 50% utilization this means more than 6.39 audio hours per active GPU hour. Non-GPU charges raise the required throughput.

Break-even lecture hours equal self-hosted minus hosted fixed monthly costs divided by hosted minus self-hosted variable cost per lecture hour, when self-hosting saves on marginal costs and incurs higher fixed costs. M6 monthly capacity equals off-peak hours × audio hours per active M6 hour × observed admission headroom fraction. Send hours beyond measured off-peak capacity to Modal.

The local Parakeet diagnostic processed two hours of verified Opus in 373.99 seconds, including startup. This is about 19.25 audio hours per hour of observed local wall time with two ONNX intra-op threads. The run incurred no hosted charges and did not measure electricity, billed compute, DeepSeek or storage. It cannot be used as a GPU utilization or M6 capacity estimate. [Development diagnostics](long-development.md)

Whisper large-v3 MLX processed the same two-hour fixture in 892.99 seconds on M6 Metal at concurrency one. That measures 8.06 audio hours per hour of local wall time for this fixture. The run excluded post-processing and queue overhead. The installed inference service returned HTTP 404 to the signed headroom probe. Off-peak usable capacity remains unmeasured. [Metal development diagnostic](long-development.md#the-same-two-hours-on-whisper-large-v3-metal)

On the separate 285.9-second AppTek development set, the local Qwen3 and Granite configurations processed about 2.93× and 1.82× real time before startup, respectively. Both ran on the existing Windows host in a four-CPU Linux container on 24 November 2026. The wall times characterize this five-clip workload. Recurring billed compute and usable serving capacity are still unmeasured. [Matched development comparison](report.md#granite-and-qwen3-local-cpu-measurements--24-november-2026)

GPU utilization, billable retries, the two-hour serving trial, live DeepSeek usage and M6 headroom are pending. Primary, fallback and quotas remain unset until the frozen RFC 007 comparisons and cost checks pass.

SOV-Transcribe-1 4-bit processed 285.88 seconds of AppTek development audio in 45.70 seconds including setup on M6, or 6.26 audio hours per active hour on this sample. The run peaked at 15.14 GiB of MLX memory and incurred no hosted charges. Sustained throughput and electricity remain unmeasured. [SOV development measurements](sov-mlx-development.json)

## DeepSeek request replay

The worker decoded the same two-hour court recording and reconstructed its archived Parakeet transcript across 660 chunks. With cleanup, study summary and notes, and Traditional Chinese translation enabled, the worker built 11 DeepSeek Flash payloads. A local HTTP double supplied fixture responses. Opening the resulting encrypted transcript verified that every archived word and its timing survived the pipeline. The provider grant balance was zero, and the replay sent zero completion requests to DeepSeek. [Long-recording diagnostics](long-development.md) · [Replay measurements](post-processing-development.json)

| Stage | Requests | Locally counted input tokens | Sum of configured output limits |
|---|---:|---:|---:|
| Cleanup | 5 | 26,098 | 120,000 |
| Summary and notes | 1 | 25,859 | 6,000 |
| Traditional Chinese translation (`zh-HK`) | 5 | 26,173 | 240,000 |
| Total | 11 | 78,130 | 366,000 |

The pinned DeepSeek-V4.1-Flash-1017 tokenizer and chat template counted the actual request messages locally. Applying the peak cache-miss price to those input counts gives $0.023439 for two audio hours. Pricing every request at its configured output limit adds $0.439200 in this illustration. Release budgeting still requires the API's reported cache hits, cache misses, completion tokens and serving latency from a live workload. [Pinned model assets](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017/tree/08c8657f02291e11b6f6b63e0e16014f8e748518) · [DeepSeek API prices](https://api-docs.deepseek.com/quick_start/pricing/) · [DeepSeek usage reporting](https://api-docs.deepseek.com/quick_start/token_usage/)

## Report-derived upload allowance

Record separate workload samples for each serving candidate and for the tested failover direction. The failover sample includes costs from the unsuccessful primary attempt and the successful fallback. Divide the variable charges for each sample by its completed lecture seconds. This spreads billable failures and retries across successful audio. The release calculation uses the highest cost rate and the lowest monthly audio capacity across the two candidates and their failover sample. [Operational evidence inputs](../../asr/README.md#measure-and-bind-the-upload-budget)

Subtract recurring fixed charges from the approved monthly budget. Divide the remaining budget by the highest rate and round down to whole audio seconds. Cap that total by measured monthly capacity. When the measured rate is zero, capacity alone sets the ceiling after fixed charges are covered. Divide by the planned member count and round down. Admission uses this per-member monthly limit when reserving whole audio seconds. Actual aggregate usage depends on the number of members admitted within the planned budget.

With measured inputs, the report also calculates constant-rate scenarios at 1,000, 10,000 and 100,000 audio hours. The capacity field shows which volumes fit the tested workload. The existing release evidence has no measured failover budget, so uploads stay gated.
