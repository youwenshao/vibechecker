# Frozen narration scripts

Frozen on 24 November 2026 for [RFC-008](../../docs/rfcs/008-narrated-study-videos.md), before comparing models on these scripts. The earlier Fourier-transform clip was a separate engineering probe.

[scripts.json](scripts.json) contains 24 original English scripts. Development and held-out sets each contain four mathematics, four computing and four science scripts. Each script has a distinct concept identifier. Use the development set for settings and diagnostics, then freeze the configurations before collecting scores on the held-out set. The English bank matches the language of the Phase 3 recognizer.

The first string in each term group is the exact spoken reference. The rest are acceptable transcription variants. Freeze the spelling alternatives with the scripts and report any cases that the recognizer cannot distinguish. The UTF-8 SHA-256 with LF line endings is b7c3a309b9d6a1da68e7a26eaf107189a5f87409228462a2a6ece383c198414c.

The scripts were written for this evaluation. They contain no lecture recordings, extracted transcript text or participant information. Keep audio, the mapping from blind IDs to models, and per-listener responses in private evaluation storage.

## Development measurements

Run from the repository root. The synthesis driver checks the frozen script hash, records the model and settings, and leaves an interrupted attempt for manual review. It does not repeat an attempt automatically.

    uv run python -m vibechecker_eval.tts_dev eleven_v4
    uv run python -m vibechecker_eval.tts_dev eleven_flash_v2_5
    uv run python -m vibechecker_eval.tts_dev eleven_v4_turbo

The ElevenLabs driver checks the available included balance and that usage extension is disabled. For Kokoro, acquire the INT8 v1.0 ONNX model and the matching v1.0 voice bundle from the pinned model release. The driver verifies both digests before synthesis. For Magpie, use the checksum-verified CPU build of NeMo-Speech.cpp 0.3.0. Run its pull command for the pinned model, tokenizer and codec, then run synthesis with network access disabled. [Kokoro model release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1) · [NeMo-Speech.cpp v0.3.0](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.0)

    uv run python -m vibechecker_eval.tts_dev kokoro-onnx-int8 --kokoro-assets artifacts/tts/kokoro
    uv run python -m vibechecker_eval.tts_dev magpie-nemo-f16 --magpie-executable /path/to/nemo-speech
    uv run python -m vibechecker_eval.tts_metrics score --asr-assets artifacts/asr/parakeet-tdt-0.6b-v2-int8 --output eval/data/tts-v0/aggregate.json

For Qwen3 and VoxCPM2, acquire the pinned GGUF files and x86-64 Linux CPU runtimes in the driver configuration. Verify the runtime archive digests and extract them separately. The driver verifies the executable and model file digests before synthesis. Qwen3 uses the Ryan preset with the 12 Hz decoder packaged in its GGUF. VoxCPM2 uses a fixed written description of an original narrator, with the same seed and 560-frame cap on every script. Both configurations run a fresh CLI process per script with four CPU threads. [Driver configuration](../src/vibechecker_eval/tts_dev.py) · [Qwen3 export](https://huggingface.co/sakasegawa/Qwen3-TTS-12Hz-1.7B-CustomVoice-GGUF/tree/a72e6c6575d67652488cdffc1c863215a9899978) · [VoxCPM2 export](https://huggingface.co/ggml-org/VoxCPM2-GGUF/tree/7ea3060b0878d56dc14325b24daadd18de7a943c) · [speech.cpp CPU release](https://github.com/nyosegawa/speech.cpp/releases/tag/v0.11.2) · [llama.cpp CPU release](https://github.com/ggml-org/llama.cpp/releases/tag/b12651)

    uv run python -m vibechecker_eval.tts_dev qwen3-tts-ryan-q8 --gguf-assets /models/qwen3 --gguf-executable /runtime/speech
    uv run python -m vibechecker_eval.tts_dev voxcpm2-q8 --gguf-assets /models/voxcpm2 --gguf-executable /runtime/llama-tts

The local commands require FFmpeg, FFprobe and the CPU packages pinned in [tts-eval.Dockerfile](../../ops/media/tts-eval.Dockerfile). To use that image, build from the repository root and mount services/media/src at `/media` and eval/src at `/eval-src`. Mount the script bank and model files read-only and the ignored measurements directory with write access. Run the same modules with `python -m` inside the container and give the mounted paths as arguments. The scoring command uses provisional local Parakeet. It normalizes playback copies to mono PCM at 24 kHz with a common loudness target. Scores count exact normalized phrase matches, treating equivalent spellings at the same location as one match.

## Offline forced alignment test

Download `model.onnx` and `vocab.json` from the pinned wav2vec 2.0 export. The runner verifies the two files and the ONNX Runtime, NumPy and RapidFuzz versions. It compares the same 12 development clips from Magpie, Qwen3, VoxCPM2 and Eleven v4. The Eleven v4 arm compares forced intervals to the saved native timing on the same samples. The test also pairs every clip with an unrelated script, tests one substituted phrase per clip, and checks digital silence. It records aggregate results. [Pinned Meta ONNX files](https://huggingface.co/facebook/wav2vec2-base-960h/tree/6d2b9ffaac8aabc45934584ee608c5fb5ee34a4e/onnx) · [CTC alignment method](https://docs.pytorch.org/audio/stable/tutorials/forced_alignment_tutorial.html)

```powershell
$alignmentAssets = 'artifacts/tts/wav2vec2-base-960h-onnx'
$alignmentOutput = 'eval/data/tts-v0/alignment-development'
uv run python ops/media/tts_alignment_dev.py --assets $alignmentAssets --no-greedy-recovery --output "$alignmentOutput/forced.json"
uv run python ops/media/tts_alignment_dev.py --assets $alignmentAssets --output "$alignmentOutput/exact-greedy.json"
uv run python ops/media/tts_alignment_dev.py --assets $alignmentAssets --parakeet-assets artifacts/asr/parakeet-tdt-0.6b-v2-int8 --output "$alignmentOutput/parakeet-recovery.json"
uv run python ops/media/tts_alignment_dev.py --assets $alignmentAssets --parakeet-assets artifacts/asr/parakeet-tdt-0.6b-v2-int8 --whole-token-recovery --output "$alignmentOutput/whole-token-recovery.json"
uv run python ops/media/tts_alignment_dev.py --assets $alignmentAssets --parakeet-assets artifacts/asr/parakeet-tdt-0.6b-v2-int8 --parakeet-boundary-trim --output "$alignmentOutput/boundary-trim.json"
```

Exact-word recovery uses a recognizable word interval only when its spelling matches the expected spoken text and the interval fits between verified neighboring words. The diagnostic keeps uncertain phrase estimates missing. Native provider boundaries help compare methods on matched audio. Human timing remains the reference for held-out scoring.

The optional second pass preserves whole timed recognizer groups such as a spoken number. A match must cover all the script token's normalized characters, with both edges at observed token boundaries. The same neighboring-time checks apply. Compare complete captions, missing word timings, anchors and mismatch controls against the Parakeet-assisted baseline.

The separate boundary-trim experiment uses exact whole-word matches. It can shorten a missing word's estimated interval by up to a total of 80 ms to fit the accepted times on either side. The remainder must have positive duration. Use the same decoder build for all comparison runs.

## Local Kokoro serving check

The study worker uses `vibechecker_media.kokoro_narration.KokoroNarration` with the pinned development weights and fixed English stock voice. Its constructor verifies both asset hashes and the runtime versions. `synthesize(text, locale="en")` returns the PCM WAV and verified caption cues used by the compositor. The two-thread serving audio has its own measured timing. Use this exact path when generating any held-out Kokoro clips and keep the existing anchor scorecard. [Serving evidence](../reports/tts-v0/kokoro-caption-development.json)

## Cantonese serving development check

The [fixed storyboard](zh-hk-development.json) covers a labelled box, an arrow and a bar chart with colloquial Cantonese, numerals and a Latin acronym. Capture uses the regular `eleven_v4` dialogue adapter and its `yue` language code. It sends only the three authored scenes and checks included balance and stock voice status before the first attempt. It preserves attempt records to avoid duplicate requests. [ElevenLabs language support](https://elevenlabs.io/docs/overview/models#eleven-v4)

```powershell
uv run python ops/media/study_cantonese_dev.py --workspace eval/data/tts-v0/cantonese-development --storyboard eval/tts/zh-hk-development.json capture
```

Use the Linux render image with PyYAML available and networking disabled. Mount the repository's `ops/media`, `eval/tts`, `services/media/src` and `eval/src` at `/scripts`, `/protocol`, `/media` and `/eval-src`. In the working directory, mount the capture at `eval/data/cantonese` with write access. Mount the [render workload benchmark](#measure-local-render-workload) credentials and test anchor at `/fixtures`.

```bash
PYTHONPATH=/media:/eval-src python /scripts/study_cantonese_dev.py --workspace eval/data/cantonese \
  --storyboard /protocol/zh-hk-development.json replay \
  --test-key /fixtures/es256_private.key --test-cert /fixtures/es256_certs.pem \
  --test-anchor /fixtures/test-ca.pem
```

Keep the capture and signed test video in ignored `eval/data`. Copy the three MP3s, their JSON receipts and `configuration.json` into a fresh workspace for any repeat. The stored response timings feed the production caption parser through an HTTP double. This check measures rendering and caption coverage. Pronunciation, human timing and locale release evidence require a separate comparison. [Cantonese development measurements](../reports/tts-v0/report.md#cantonese-serving-development-check)

## Blind development pilot

    uv run python -m vibechecker_eval.tts_metrics prepare-listening --output eval/data/tts-v0/blind-development
    uv run python -m vibechecker_eval.tts_metrics score-listening --private-map eval/data/tts-v0/blind-development/private-map.json --ratings /private/ratings-01.csv --output eval/data/tts-v0/blind-development/aggregates.json

Give consented participants one of the offline HTML forms and its audio files from the listener folder, rotating forms. Keep the private map separate. Each form assigns one pair to each script. Across all forms every script is compared for every candidate pair, with positions A and B balanced within each pair. The forms accept an assigned code, preference or tie, and two clarity scores. They export a local CSV. The scorer rejects duplicate participant-task rows and produces tie-weighted preference with crossed listener/script bootstrap intervals where both dimensions have coverage. It reports aggregates only.

## Held-out synthesis and review

Complete development selection and record the reasons for any unavailable candidates before freezing a shortlist. The `vibechecker_eval.tts_holdout` command binds the selected configurations to the checksummed script and anchor inventories. It creates the shortlist once. Each synthesis command records first attempts for one locked configuration. ElevenLabs arms use the existing included-balance check. Kokoro uses the renderer's exact two-thread runtime and measures anchor edges on the frames from the same synthesis as the audio. Magpie takes `--magpie-executable` and `--magpie-model-dir` at freeze and synthesis. Its lock includes the executable, model index, weights, codec and tokenizer files. The driver opens the verified assets directly, which also works with a read-only model directory.

The following illustrates the commands for a two-candidate shortlist. Supply the actual locked candidates and their runtime arguments for the study.

```powershell
$studyEval = 'eval/data/tts-v0/held-out-study'
uv run python -m vibechecker_eval.tts_holdout --workspace $studyEval freeze --candidates eleven_v4 kokoro-onnx-int8
uv run python -m vibechecker_eval.tts_holdout --workspace $studyEval synthesize kokoro-onnx-int8 --kokoro-assets artifacts/tts/kokoro
uv run python -m vibechecker_eval.tts_holdout --workspace $studyEval synthesize eleven_v4
uv run python -m vibechecker_eval.tts_holdout --workspace $studyEval prepare
```

Preparation verifies the complete locked set before publishing the review directory. It decodes and loudness-normalizes the audio once, then copies the same PCM files into the listening and caption kits. The caption kit under `review/captions/annotator` contains opaque clip filenames and a prompt list. The candidate mapping, raw observations, estimated anchor timings and comparison hashes stay in the private workspace. The scorecard counts a missing or ambiguous native estimate as missing. Magpie, Qwen3 and VoxCPM2 need a declared aligner to add timing evidence.

The four-arm comparison is prepared under ignored `eval/data/tts-v0/held-out-study`. Create one verified ZIP per form in `listener-packets` with the following command. Each ZIP contains the HTML and its own opaque WAVs. The packet builder checks all assignments and WAV hashes against the frozen comparison.

```powershell
uv run python -m vibechecker_eval.tts_holdout --workspace $studyEval prepare-listener-packets
```

A complete first pass assigns one ZIP to each of six consented students. The six returned CSVs cover 72 tasks, with all 12 scripts and six listener codes in every model matchup. Give each student their assigned code separately and have them extract the ZIP before opening the HTML. Keep the returned CSVs in the private study workspace. The timing kit contains `review.html`, `prompts.json` and 48 WAVs. [Held-out synthesis measurements](../reports/tts-v0/report.md#held-out-synthesis-and-review-preparation--24-november-2026)

Save `listening-roster.json` under the study workspace. Set `listening_map_sha256` to the digest of `review/listening/private-map.json`, then add only consented students to `participants` using their assigned code as the key. Each entry records the integer `form` and a `ratings` path relative to the roster. Use `null` while waiting for a CSV. For example, one entry can read `"example-code": {"form": 1, "ratings": "incoming/example-code.csv"}`. Keep consent records separate. Remove an entry when a student withdraws.

Preview aggregate preferences by running `score-listening` with `--private-map "$studyEval/review/listening/private-map.json"`, `--listening-roster "$studyEval/listening-roster.json"` and the desired `--output` path. Run the caption scorer with `review/captions/clip-map.json` and `review/captions/estimates.csv`. The aggregates carry the shortlist and comparison hashes. The Phase 3 recognizer must be locked before measuring release round-trip recall. The verified WAVs for that run are in `review/playback`, with checksums in `review/observations.json`.

### Technical-term and number round trip

Use the exact ASR runtime declared by the passing Phase 3 report. The scorer verifies the report, runtime configuration, complete frozen comparison and normalized audio hashes before loading the selected recognizer. It records aggregate term and number counts and the report, candidate and comparison digests in `round-trip.json`. Failed clips remain in the denominators. The scorer leaves an attempt record if execution is interrupted.

```powershell
uv run python -m vibechecker_eval.tts_roundtrip --workspace $studyEval --asr-report eval/reports/asr-v0/report.json --runtime-config eval/data/asr/whisper-cuda-runtime.json --model-dir artifacts/asr/whisper-large-v3
```

The example assumes the eligible report selected that Whisper configuration. For a selected hosted recognizer, omit the local weights and pass `--allow-hosted` when the processor and usage budget are approved. Use `--development` for a prepared development comparison with a provisional local runtime. The resulting report carries the development split and has no Phase 3 release identity.

### Assemble a release report

Save the timing aggregate alongside the locked round trip. The release assembler re-scores the current roster's CSVs directly. Prepare an operations JSON with the same `split`, `script_bank`, `shortlist_sha256` and `comparison_sha256` values as `review/observations.json`. Record `consented_student_study`, `pricing_as_of` as an ISO date, `members_covered`, and the approved `draft_budget_usd_micros` and `render_budget_usd_micros`. One USD is one million micros. Keep the source study material and workload receipts in the private workspace.

| Operations field | Required measurements |
| --- | --- |
| `draft` | `successful_jobs`, `failed_jobs`, `monthly_attempt_capacity` and `costs_usd_micros` with `storyboard` and `fixed_share` |
| `renders`, keyed by candidate model | The same job counts and capacity, plus `configuration_sha256`, `concurrency`, `rendered_ms` and `attempt_wall_ms`. Include cost totals for `narration`, `alignment`, `worker`, `signing`, `storage`, `egress` and `fixed_share`. |
| `rights`, keyed by candidate model | `provider`, `voice_id`, `provenance`, `approved` and an HTTPS `source` documenting use rights |

The assembler reports each candidate's configuration SHA-256 even when operations evidence is missing. Use that digest to tie cost and latency measurements to the same serving configuration as the evaluated clips. Record explicit zeroes for cost categories that incurred no recurring expense. [Quota calculation](../reports/tts-v0/cost.md#monthly-allowances)

```powershell
uv run python -m vibechecker_eval.tts_release_report --workspace $studyEval --asr-report eval/reports/asr-v0/report.json --listening-roster "$studyEval/listening-roster.json" --timing "$studyEval/timing-aggregate.json" --operations "$studyEval/operations.json" --output "$studyEval/release.json" --enforce
```

The command rechecks the locked comparison and WAV hashes and verifies that the scorers used the prepared listening map, caption map and caption estimates. Each CSV must match the code and form recorded in the roster. Use the earlier `--listening` aggregate option for diagnostic reporting. It records the evidence digests and candidate eligibility. With `--enforce`, an ineligible report exits with status 1 and has no selected voice or quotas. Invalid or mismatched evidence exits with status 2. A passing report carries the exact Phase 3 release and runtime identity required by study admission.

### Measure local render workload

Run [study_render_bench.py](../../ops/media/study_render_bench.py) in the Linux render image with the repository's media and eval Python sources and PyYAML 6.0.3 available. Cap the container at two CPUs and 4 GiB. Mount the comparison, C2PA SDK test key and certificate chain, and the intended test CA certificate read-only. The intermediate CA at the end of the SDK's ES256 test chain can serve as the private anchor for this benchmark. Disable external networking. [SDK test fixtures](https://github.com/contentauth/c2pa-python/tree/v0.39.0/tests/fixtures)

```bash
PYTHONPATH=services/media/src:eval/src python ops/media/study_render_bench.py \
  --workspace eval/data/tts-v0/held-out-study --bank eval/tts/scripts.json \
  --test-key /fixtures/es256_private.key --test-cert /fixtures/es256_certs.pem \
  --test-anchor /fixtures/test-ca.pem \
  --output eval/data/tts-v0/local-render-replay.json
```

The runner checks the original audio and captions against the locked comparison before replaying them. Each candidate renders one short, one standard and one long fixture. The worker uses its usual lease, encryption, composition and signing code with local queue and storage doubles. The report measures batch and per-attempt wall time, CPU time, peak cgroup memory and output bytes. The missing-caption and untrusted-credential controls verify that both attempts fail before saving.

To measure overlapping workers, run two copies on the same host in separate capped containers with different output paths. Set `--workload-rotation 1` on the second worker to start its three workload groups at a different point. Use the recorded start and finish times to check actual overlap and count all attempts when comparing work per rendered minute. The release `operations.json` uses measured billing and capacity for the deployment's actual dispatcher and workload. [CPU and storage measurements](../reports/tts-v0/cost.md#local-render-replay)

## Held-out caption anchors

[held-out-anchors.json](held-out-anchors.json) freezes four ordered phrases on each of the 12 held-out scripts, including technical terms and spoken numbers. It was frozen before any held-out samples were synthesized. Its UTF-8 SHA-256 with LF line endings is `1b5ff8ef5dcdca5645f1123f333e51d140eacfb5124caf244d6d5a03858e6569`.

Open `review/captions/annotator/review.html` with its WAVs alongside it. The page runs offline and shows opaque clip IDs and the frozen phrases. Keep `clip-map.json` and `estimates.csv` in the private evaluation workspace. A fresh `prepare` creates the review page. The following command adds it to an existing frozen bundle after verifying the map, prompts and audio hashes.

```powershell
$studyEval = 'eval/data/tts-v0/held-out-study'
uv run python -m vibechecker_eval.tts_holdout --workspace $studyEval prepare-caption-form
```

Label each phrase from the onset of its first spoken word through the end of its last spoken word. Treat spoken numeral and acronym equivalents as the same phrase. The form captures integer milliseconds from the playhead and accepts typed corrections. Mark a phrase absent only after listening. Both blank timing columns in an exported row mean the phrase was judged absent. A phrase you have yet to review stays out of the CSV. You can reload a saved CSV or combine nonconflicting exports in the form. Adjudicate conflicting marks before scoring. The human and estimated CSVs use the columns `clip,anchor,start_ms,end_ms` on the same playback timeline.

Keep the private clip map and CSVs under ignored `eval/data`. The map has `split` set to `held_out`, `anchors_sha256` and a `clips` object keyed by each 24-character lowercase hex ID. Each clip records `candidate`, `script` and `duration_ms`. Share only opaque IDs and the associated phrases with annotators. The scorer verifies the script bank and anchors, then reports matching coverage, missing and invalid or out-of-order timings, and paired median and p95 absolute errors for starts and ends. It publishes aggregate counts without clip IDs.

Save the completed human CSV as `$studyEval/review/captions/human.csv` and score it against the frozen estimates.

```powershell
$captionReview = "$studyEval/review/captions"
uv run python -m vibechecker_eval.tts_anchors --manifest "$captionReview/clip-map.json" `
  --human "$captionReview/human.csv" --estimates "$captionReview/estimates.csv" `
  --output "$studyEval/timing-aggregate.json"
```
