# ASR evaluation

Run from the repository root on Python 3.12 with FFmpeg on `PATH`. The protocol and acceptance criteria are in [RFC 007](../../docs/rfcs/007-speech-recognition.md). [Source rights](LICENSES.md) lists the public corpora and the access checks for each.

## Freeze the inventory

Place a JSON array of recording models under ignored `eval/data/`. Each record has an opaque `id`, `source`, relative `audio`, `audio_sha256`, linked `speakers` and `session`, length in `seconds`, and a human `reference`. Add documented `accent` and preselected `terms` as appropriate. Use `kind: "silence"` with an empty reference for non-speech controls. For `kind: "long"`, include `first_reference`, `last_reference` and timed `anchors`. Recordings permit only the processor IDs listed in `allowed_hosted`.

```powershell
uv run python -m vibechecker_eval.asr freeze eval/data/asr/intake.json eval/data/asr/frozen.json
```

The freezing command assigns connected speaker, session and duplicate-audio groups to one split and prints the inventory SHA-256. When reusing sources, repeat `--dev-exposure path/to/prior-frozen.json` for every historical development inventory from those sources. Each exposure inventory must contain only development rows. Use stable publisher IDs when preparing a new excerpt. The freeze marks linked groups development-only before partitioning. Save the exposure inventory hashes, source revision, rights decisions and configuration digest with the run. Keep all content and per-recording output inside the ignored data directory.

Before inference, run `report --inventory` with a fresh `--reports` directory and omit `--predictions`. The output counts available held-out groups, reference words, glossary terms, room tone and long recordings. In the JSON, check `inventory_coverage.sufficient` and `hosted_unapproved_recordings` before spending provider credits. An inventory containing prospective lectures requires the current `--lecture-consent` register. Release still requires measured candidate performance and operations evidence.

## Prospective lecture intake

Collect 20–30 previously unevaluated real lectures with at least 20 independent speaker and session groups. Ask the curator to verify the complete verbatim reference and check the audio, speaker metadata, accent attribution and membership against earlier exposure inventories. Keep the written permissions for speakers, institutional conditions and the allowed processing environments with that review. Review the consent terms before taking recordings to any managed compute environment such as Modal. Public corpus excerpts are development or public held-out material under the applicable source terms.

Keep a single current private JSON register under `eval/data/` keyed by the same opaque recording IDs used in the `source: "prospective"`, `kind: "lecture"` intake rows. For each grant record these fields.

| Field | Value |
|---|---|
| `evidence_sha256` | SHA-256 of the reviewed private evidence bundle covering permission and human reference verification |
| `audio_sha256` | SHA-256 of the exact evaluation audio |
| `reference_sha256` | SHA-256 of the UTF-8 bytes of the inventory's decoded `reference` string, with no changes to spaces or line endings |
| `acquired_on` | ISO date when acquisition and permission review were complete |
| `valid_through` | Last approved UTC date, inclusive, or JSON `null` when the written permission has no expiration |
| `processors` | `local` and exactly the hosted candidate IDs permitted in the row's `allowed_hosted` |

```powershell
uv run python -m vibechecker_eval.asr freeze eval/data/asr/intake.json eval/data/asr/frozen.json `
  --lecture-consent eval/data/asr/lecture-consent.json
```

Freeze binds each lecture to the reviewed grant. Use the same current register with `infer --split prospective` and `report --inventory` for this inventory. The aggregate report lists the date the cohort finished acquisition. It keeps the per-recording grants and evidence private.

On withdrawal remove the affected key from the current register and apply the agreed retention and deletion terms to the private copies and derived results. Inference checks the current grant between chunks and again before finalizing predictions. A request already in flight follows the provider's deletion procedure. Scoring needs every grant to remain active and bound to the frozen inventory. Use a fresh report output directory when making a new release decision. A refused run leaves earlier report files available for audit. Document the impact on any previously distributed aggregate report under the approved terms.

## AppTek development sample

Run `uv run python ops/media/apptek_dev.py` to fetch one excerpt per accent from a pinned AppTek revision. Freeze `eval/data/asr-apptek-five/inventory.json` to examine speech recognition and timing before assembling the larger evaluation. This set is for development.

Include `eval/data/asr-apptek-five/frozen.json` and `eval/data/asr-apptek-dev/frozen.json` as development exposures when freezing a larger AppTek intake. The five-clip run and the earlier two Scottish excerpts both preserved publisher speaker IDs.

## Adult read-English development sample

Download the original `speechocean762.tar.gz` from [OpenSLR resource 101](https://www.openslr.org/101/). The script verifies the archive hash before reading the publisher's age, utterance and prompt tables. It samples two utterances each from 24 seeded speakers age 18 or older, with no pronunciation-score filter. The intake copies only the selected original WAVs and records their hashes. All rows are marked development-only with no hosted permissions.

```powershell
uv run python ops/media/speechocean_dev.py path/to/speechocean762.tar.gz eval/data/asr-speechocean-adult
uv run python -m vibechecker_eval.asr freeze eval/data/asr-speechocean-adult/inventory.json eval/data/asr-speechocean-adult/frozen.json
```

Run Parakeet INT8 locally using the pinned weights and `infer --parakeet-threads 2`. Run the Qwen3 llama.cpp launcher below on the same inventory. Score against the published prompts as a read-speech diagnostic and keep the report separate from the held-out comparison. [Aggregate measurements](../reports/asr-v0/read-speech-development.md)

## Scottish reference review

The VCTK intake reads bounded ranges from the University of Edinburgh's original ZIP and caches them under ignored `eval/data`. It uses microphone 1 and stages mono 16 kHz PCM WAVs with the original and converted audio hashes. It excludes normalized prompts appearing for at least 15 Scottish speakers, then walks a seeded window of the publisher's audio file order until it has 320 prompt words per speaker. Each remaining selected prompt appears once across the review set. [Publisher archive and license](https://datashare.ed.ac.uk/items/30e7453c-9ea8-48b4-8e18-f96d0dc62928)

```powershell
uv run python ops/media/vctk_review.py eval/data/asr-corpora/vctk eval/data/asr-vctk-scottish-review
```

The command produces `review.json` and the local WAV files. Use the published prompt as a starting point for listening to each clip. Record a reviewer identifier and the verbatim reference for usable clips. The review file becomes an evaluation intake only after curator approval, verification of cross-source speaker links, and a protocol revision admitting the source. Recalculate the word coverage from the reviewed references before freezing.

## EdAcc conversational reference review

The EdAcc intake reads the original publisher's test annotations from the first 8 MiB of the release archive. It reads speaker labels and reference text from the pinned Hugging Face Parquet files without fetching their audio columns. It joins the publisher's timed turns to the mirror and links physical recordings that share either participant. The publisher's validation split contributes to the metadata audit. Audio staging uses only the publisher's test turns. [Source terms and coverage](LICENSES.md#edacc-conversational-reference-audit)

```powershell
uv run --with pyarrow==26.0.1 python ops/media/edacc_review.py eval/data/asr-corpora/edacc-v1.0-pinned capture
uv run python ops/media/edacc_review.py eval/data/asr-corpora/edacc-v1.0-pinned screen
uv run python ops/media/edacc_review.py eval/data/asr-corpora/edacc-v1.0-pinned stage eval/data/asr-edacc-review
```

Staging fetches the selected viewer WAVs after matching speaker, exact mirror text and accent to the pinned metadata. It checks duration against the publisher timing and records source and converted WAV hashes. Listen to each cut, verify its speaker and verbatim text, and record the reviewer and corrected reference in `review.json`. Verify identities across sources and resolve the Mainstream US English label before admitting material to a revised protocol. The review files carry no hosted permissions and are kept under ignored `eval/data`.

## Southern US reference review

The DASS2019 intake checks the original University of Georgia reel transcripts for single-informant turns with 4 or more normalized words and durations of 1.5–30 seconds. It excludes overlap, doubtful text and other marked turns. For each speaker, it takes the first 340 or more eligible words from the first suitable reel. The published transcripts are manual and time-aligned at turn level. [Publisher files and use terms](https://www.lap.uga.edu/Projects/DASS2019/readme_DASS2019.txt)

```powershell
uv run python ops/media/dass_review.py eval/data/asr-dass-southern-review/source eval/data/asr-dass-southern-review/staged --stage-speakers 32
```

The default screens transcripts without fetching audio. With `--stage-speakers`, the command selects a seeded subset of eligible speakers, fetches only the requested WAV header and PCM ranges, and emits 16 kHz mono clips. It records the exact transcript, source PCM and clip checksums. Reviewers should verify the reference, speaker isolation, and both cut points by listening. All reels for one informant share an interview identifier. Recalculate coverage and check links across corpora before admitting reviewed rows to a new protocol revision. The review manifest has no hosted permissions.

### Reserved development interviews

The local diagnostic uses four whole interviews from the pinned 32-interview sheet. The exporter verifies the sheet and every selected clip and preserves the original group IDs. Supply the resulting frozen file through `--dev-exposure` when preparing any later comparison that contains DASS material. [Protocol revision](../../docs/rfcs/007-speech-recognition.md#revision-6--historical-southern-speech-development)

```powershell
$studyDir = 'eval/data/asr-dass-southern-development'
New-Item -ItemType Directory $studyDir -Force | Out-Null
uv run python -m ops.media.dass_review --development-inventory `
  eval/data/asr-dass-southern-review/staged/review.json "$studyDir/intake.json"
uv run python -m vibechecker_eval.asr freeze "$studyDir/intake.json" "$studyDir/frozen.json"
```

Run Parakeet INT8 with two ONNX threads and the frozen runtime snapshot under the Linux CPU image with networking disabled. Set `--audio-root eval/data` when using the manifest paths as written. For the Metal comparison, copy the same frozen manifest to the root of a private `eval/data` tree and retain the relative paths for its checked WAVs. Run the matched Whisper capture command with `--split dev` and the pinned FP16 weights. The development report scores the publisher's original words and measures the fraction of normalized hypothesis words that have usable timestamps. [Matched Whisper capture](#matched-metal-and-cuda-comparison) · [Aggregate diagnostic](../reports/asr-v0/dass-southern-development.json)

## NPTEL technical lecture reference review

Download `nptel-pure-set.tar.gz` from NPTEL2020 release v0.1 and save it under ignored `eval/data`. The intake verifies the archive hash, joins its video IDs to a pinned TIE Shorts release, and checks speaker overlap across the publisher's splits. The default command reads no audio. With `--output`, it fetches only the short clips linked to a historical recording-specific attribution label and verifies their LFS digests and decoded durations. [NPTEL2020 project](https://github.com/AI4Bharat/NPTEL2020-Indian-English-Speech-Dataset#downloads) · [Source audit](LICENSES.md#tie-shorts-technical-lecture-audit)

```powershell
uv run python ops/media/nptel_tie_review.py eval/data/asr-corpora/nptel2020/nptel-pure-set.tar.gz
uv run python ops/media/nptel_tie_review.py eval/data/asr-corpora/nptel2020/nptel-pure-set.tar.gz --output eval/data/asr-nptel-tie-review
```

The output pairs 16 kHz mono WAVs with the publisher's text and clip boundaries in `review.json`. Verify the lecturer, both cut points and the verbatim transcript. Resolve the recording and caption terms before scoring. Keep each lecturer and all excerpts of the same video in one split across both NPTEL sources. The review rows carry no hosted-processing permissions.

## Record model evidence

`infer` supports `scribe-v3`, `assemblyai-stt-3.7`, `gemini-3.5-transcribe`, `nova-3`, `soniox-async-v6`, `speechmatics-enhanced`, `azure-llm-speech-202609`, `deepseek-asr`, `whisper-large-v3`, `parakeet-tdt-0.6b-v2`, `cohere-transcribe-03-2026`, `canary-qwen-2.5b`, `granite-speech-5.0-2b` and `qwen3-asr-1.7b`. Whisper and Parakeet use the media package's respective extras. Download the pinned weights and pass the local directory with `--model-dir`. For Cohere, Canary and the loopback llama.cpp models, use the instructions below. The hosted paths read credentials from the environment or the ignored root `.env.local`. The evaluator verifies the checksum of every selected audio file and processor permission before an API call. [Whisper conversion](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) · [Parakeet INT8 ONNX weights](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx/tree/0bbb45a3365852604aef28b538a8f066f4ccaa85)

Provide the SHA-256 of the candidate configuration with `--artifact` and its failure domain with `--domain`. Lock the held-out shortlist as a JSON object with `inventory_sha256` and `artifacts`, a mapping from candidate ID to configuration SHA-256. `infer --split test` and `infer --split prospective` check this lock. The default `--split dev` allows model and process checks while the held-out cohorts are being assembled.

For a candidate that may serve lecture uploads or the Phase 4 narration round trip, create its runtime configuration in the same software environment as the intended worker before locking the shortlist. This command records the selected adapter, settings, FFmpeg version, package versions and local weight checksums. Use its SHA-256 as the candidate's artifact and pass the same file to `infer --runtime-config` with the matching model arguments. The scorer carries `runtime_verified` through to the candidate report. The narration round trip requires that verification on the selected model's evidence.

For hosted recognition, this records the client adapter and request settings. Capture Scribe with `--zero-retention` when using that request setting. Record service revisions separately when the provider makes them available. The deployed Whisper profile uses CUDA and `int8_float16`.

```powershell
uv run python -m vibechecker_eval.asr_runtime --candidate whisper-large-v3 --device cuda --precision int8_float16 --model-dir artifacts/asr/whisper-large-v3 --output eval/data/asr/whisper-cuda-runtime.json
```

For a recoverable interruption, use a new `--output` directory and specify the earlier candidate directory with `--retry-from`. The inventory and configuration hashes must match. Successful recording and arm pairs from the earlier output are skipped on retry. Include both directories in the report.

For other recognizers, write `predictions.jsonl` records containing `id`, `arm` (`plain` or `glossary`), `text`, wall-clock `seconds` and optional `words` (`text`, `start_ms`, `end_ms`). Place `candidate.json` alongside it with `id`, `artifact`, `domain`, a boolean `glossary`, and `predictions_file`, the SHA-256 of the exact JSONL file. Every directory containing test or prospective predictions also needs `inventory_sha256` for the exact frozen comparison. The report combines multiple directories for the same candidate when their configurations agree and their recording/arm keys are distinct. Historical candidate files can supply `cost_per_hour`, `cost_reviewed` and `serving_runtime_seconds` as summary fields. Supply the bound `--operations` input for release.

```powershell
uv run python -m vibechecker_eval.asr report --inventory eval/data/asr/frozen.json `
  --predictions eval/data/asr/whisper-dev eval/data/asr/whisper-test `
  --shortlist eval/data/asr/shortlist.json --enforce
```

The command writes aggregate JSON and Markdown. Development, source and held-out statistics use distinct fields. Add `--runtime-config path/to/primary.json path/to/fallback.json` with the original snapshots under `eval/data` when generating release evidence. The report checks their exact digests against the shortlist and embeds the selected pair's snapshots when the release passes. `--enforce` returns a failure status until a passing pair in independent domains has supported, verified runtime configurations and meets the operating gates below.

### Gemini 3.5 Transcribe

The development profile sends shared VAD chunks as inline WAV with `store: false` through Interactions v1beta. Both arms use verbatim mode and the same English language hints. Plain recognition requests native word timestamps. Glossary recognition requests custom vocabulary and returns text because Google makes the two features mutually exclusive. The provider-side build identifier is unreported. Free-tier terms permit product improvement use. Use an approved synthetic input and an evaluation project whose billing and data terms permit the run. [Request and annotation schema](https://aistudio.google.com/docs/transcribe#configuration-reference) · [Interaction storage](https://aistudio.google.com/docs/interactions-overview#data-storage-retention) · [Pricing and data terms](https://aistudio.google.com/docs/models/gemini-3.5-transcribe#pricing)

With the fixed-point decoder on `PATH`, capture the runtime and pass its digest to `infer --split dev`. Use an inventory that permits `gemini-3.5-transcribe` for each selected recording. The evaluator reads `GEMINI_API_KEY` from the environment or `.env.local`. The snapshot has no serving profile.

```powershell
$geminiRuntime = 'eval/data/asr-gemini-dev/runtime.json'
uv run python -m vibechecker_eval.asr_runtime --candidate gemini-3.5-transcribe --output $geminiRuntime
$geminiDigest = (Get-FileHash $geminiRuntime).Hash.ToLowerInvariant()
uv run python -m vibechecker_eval.asr infer --split dev --candidate gemini-3.5-transcribe --domain google `
  --artifact $geminiDigest --runtime-config $geminiRuntime --inventory eval/data/asr-gemini-dev/frozen.json `
  --audio-root eval/data/asr-gemini-dev --output eval/data/asr-gemini-dev/results
```

### Deepgram Nova-3

The English batch adapter pins `nova-3-general` version `2026-11-13.34821` and UUID `24deafc2-0f98-4cbe-96bc-82fa678de7ae`. It checks the returned version and UUID before accepting each chunk. The evaluator records native word timings, sends each glossary entry as its own keyterm in the biased arm, and stops a run if the revision changes. `--zero-retention` is required. The adapter sends `mip_opt_out=true` and `redact_usage=true` and removes the query string from local HTTP request logs. Confirm the project's credit allowance and processor permissions before submitting benchmark audio. [Batch API](https://developers.deepgram.com/reference/speech-to-text/listen-pre-recorded) · [Model metadata](https://developers.deepgram.com/guides/fundamentals/model-metadata) · [Opt-out and usage metadata](https://developers.deepgram.com/trust-security/your-data) · [Usage redaction](https://developers.deepgram.com/docs/redact-usage)

```powershell
$config = 'eval/data/asr/nova-3-runtime.json'
uv run python -m vibechecker_eval.asr_runtime --candidate nova-3 --zero-retention --output $config
$artifact = (Get-FileHash $config).Hash.ToLowerInvariant()
uv run python -m vibechecker_eval.asr infer --candidate nova-3 --zero-retention --domain deepgram `
  --runtime-config $config --artifact $artifact --inventory eval/data/asr/frozen.json `
  --audio-root eval/data/asr --output eval/data/asr/nova-3-dev
```

### Soniox async v6

The evaluator freezes `stt-async-v6` and the global API endpoint, sends the shared WAV chunks with English language hints in strict mode, and verifies the model and file IDs on job replies. The biased arm uses `context.terms`. Word intervals span the original subword timings when the tokens align to the returned transcript. Timing coverage excludes phrases that have one shared token interval across multiple words. [Async API](https://docs.soniox.com/stt/async/async-transcription) · [Token timestamps](https://docs.soniox.com/stt/concepts/timestamps) · [Glossary context](https://docs.soniox.com/stt/concepts/context)

Soniox keeps the upload and transcription as separate resources. The adapter deletes both identified resources before accepting a result and ends the run if creation is uncertain or cleanup cannot be confirmed. For an interrupted request, reconcile files and transcriptions in the evaluation project before retrying. The API can retain async resources for up to 30 days. The serving profile remains pending verified cleanup recovery and retention terms. [Async retention](https://docs.soniox.com/security-and-privacy) · [Transcription deletion](https://docs.soniox.com/api-reference/stt/transcriptions/delete_transcription)

```powershell
$config = 'eval/data/asr/soniox-async-v6-runtime.json'
uv run python -m vibechecker_eval.asr_runtime --candidate soniox-async-v6 --output $config
$artifact = (Get-FileHash $config).Hash.ToLowerInvariant()
uv run python -m vibechecker_eval.asr infer --candidate soniox-async-v6 --domain soniox `
  --runtime-config $config --artifact $artifact --inventory eval/data/asr/frozen.json `
  --audio-root eval/data/asr --output eval/data/asr/soniox-async-v6-dev
```

### Speechmatics Enhanced

The evaluator freezes the EU1 batch endpoint, English Enhanced operating point and JSON v2 output. The biased arm sends `additional_vocab` in the request body. Filler words stay in the transcript, and the evaluator retains native word times where valid. Transcript metadata must confirm the English Enhanced configuration. The API does not document a build identifier for the models behind Enhanced, so the runtime snapshot records that revision as unreported. [Batch request settings](https://docs.speechmatics.com/api-ref/batch/create-a-new-job) · [Transcript metadata and timings](https://docs.speechmatics.com/api-ref/batch/get-the-transcript-for-a-transcription-job)

Deletion must be confirmed before accepting a result. After an uncertain create response, the adapter checks the latest jobs for a matching opaque reference and upload filename, attempts to delete the matching job, and stops the run. The usage endpoint reports job usage rather than a remaining credit balance. Live recognition, cleanup recovery and serving eligibility are pending. [List jobs](https://docs.speechmatics.com/api-ref/batch/list-all-jobs) · [Delete associated resources](https://docs.speechmatics.com/api-ref/batch/delete-a-job) · [Usage fields](https://docs.speechmatics.com/api-ref/batch/get-usage-statistics)

```powershell
$config = 'eval/data/asr/speechmatics-enhanced-runtime.json'
uv run python -m vibechecker_eval.asr_runtime --candidate speechmatics-enhanced --output $config
$artifact = (Get-FileHash $config).Hash.ToLowerInvariant()
uv run python -m vibechecker_eval.asr infer --candidate speechmatics-enhanced --domain speechmatics `
  --runtime-config $config --artifact $artifact --inventory eval/data/asr/frozen.json `
  --audio-root eval/data/asr --output eval/data/asr/speechmatics-enhanced-dev
```

### Azure LLM Speech

Set `AZURE_SPEECH_REGION` to the region of the configured Speech resource in the environment or ignored `.env.local`. The runtime capture and evaluation also accept `--azure-region`. The region is part of the captured settings and must match at inference. The adapter uses the shared fast transcription REST API `2025-10-15` with enhanced mode, `en-US`, and native millisecond word timings. It sends `phraseList` only in the glossary arm. [Regional availability](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/regions?tabs=llmspeech) · [Fast transcription schema](https://learn.microsoft.com/en-us/rest/api/speechtotext/transcriptions/transcribe?view=rest-speechtotext-2025-10-15) · [Phrase lists](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/improve-accuracy-phrase-list)

Azure rolls out Enhanced model updates server-side. The documented response supplies no model build identifier. The snapshot records September 2026 as the expected release and the returned release as unreported. Until the resource's build is verified, the evaluator permits development trials only. Confirm included Enhanced usage with the resource owner before uploading approved recordings. [Azure model release behavior](https://learn.microsoft.com/en-us/azure/ai-services/speech-service/llm-speech?pivots=programming-language-python&tabs=new-foundry%2Clinux%2Cwindows)

```powershell
$config = 'eval/data/asr/azure-llm-speech-runtime.json'
uv run python -m vibechecker_eval.asr_runtime --candidate azure-llm-speech-202609 --output $config
$artifact = (Get-FileHash $config).Hash.ToLowerInvariant()
uv run python -m vibechecker_eval.asr infer --candidate azure-llm-speech-202609 --domain azure `
  --runtime-config $config --artifact $artifact --inventory eval/data/asr/frozen.json `
  --audio-root eval/data/asr --output eval/data/asr/azure-llm-speech-dev
```

### Compare upload preparation across hosts

Keep the same Opus bytes and manifest under ignored `eval/data` on both hosts. The manifest maps opaque fixture labels to `audio`, a path beside or below the manifest, `audio_sha256`, and `reserved_seconds`. Capture with the intended worker checkout, FFmpeg and FFprobe on `PATH`, and its pinned Python dependencies. The replay checks the exact upload bytes, uses the worker's mono Ogg Opus verifier and records the decoded PCM digest, chunk boundaries and WAV digests without calling a recognizer.

```powershell
uv run python ops/media/asr_preprocessing_replay.py capture eval/data/preprocessing/uploads.json eval/data/preprocessing/linux.json
uv run python ops/media/asr_preprocessing_replay.py capture eval/data/preprocessing/uploads.json eval/data/preprocessing/m6.json
uv run python ops/media/asr_preprocessing_replay.py compare eval/data/preprocessing/linux.json eval/data/preprocessing/m6.json --enforce
```

Run each capture on its matching host, then bring the two JSON files together for comparison. `--enforce` exits with status 1 if any prepared input differs. The comparison measures preprocessing only. The serving worker still verifies its installed runtime against the passed candidate's frozen snapshot. [Measured Linux and M6 comparison](../reports/asr-v0/long-development.md#upload-preprocessing-across-linux-and-m6)

### Build the same hosted ASR decoder on Linux and M6

Download the pinned FFmpeg 9.0.2 and Opus 1.6.1 source archives. Run the script on Linux x86-64 and M6 with a C compiler, `make`, `pkg-config` and `tar` with xz and gzip support. It checks both source hashes and builds FFmpeg and FFprobe with fixed-point libopus. The tools accept mono Ogg Opus uploads and 16-bit PCM WAV evaluation fixtures. [FFmpeg source and signatures](https://ffmpeg.org/download.html) · [Opus source and checksum](https://opus-codec.org/release/stable/2026/01/14/libopus-1_6_1.html)

```sh
sh ops/media/build_asr_decoder.sh eval/data/ffmpeg-9.0.2.tar.xz eval/data/opus-1.6.1.tar.gz eval/data/asr-decoder
PATH="$PWD/eval/data/asr-decoder/ffmpeg:$PATH" uv run python ops/media/asr_preprocessing_replay.py capture eval/data/preprocessing/uploads.json eval/data/preprocessing/fixed-point.json
```

Use the built tools when capturing hosted recognizer configurations. Point `MEDIA_HOSTED_DECODER_DIR` at the Linux build's `ffmpeg` directory when assembling the hosted Modal image. On M6, prepend the absolute directory containing its two binaries to `PATH` in `media-service.json`. Verify the two runtime snapshots and replay the prepared audio with both builds before collecting release measurements. The fixed-point path must be evaluated with the frozen comparison before it is used for real uploads. [Matched build evidence](../reports/asr-v0/long-development.md#fixed-point-opus-builds)

### Compare recognition with stock and fixed-point Opus

Use the pinned five-clip AppTek development inventory, the Parakeet INT8 model directory, and the Linux build from the preceding section. Install both builds' dependencies in the same environment and leave stock FFmpeg on `PATH` at startup. The short comparison encodes each checked WAV once as mono 24 kbps Opus and reuses those bytes for both decoder runs. It reports WER against the published references.

```sh
uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 python ops/media/asr_decoder_dev.py apptek \
  eval/data/asr-apptek-five/frozen.json artifacts/asr/parakeet-tdt-0.6b-v2-int8 \
  eval/data/asr-decoder/ffmpeg eval/data/asr-decoder-apptek
```

To replay the continuous recording, use the pinned two-hour Opus file. Run the same model and two intra-op threads for both decoder versions. The comparison reports normalized edits between the two hypotheses and time shifts for aligned tokens. Audio, hypotheses and individual timestamps stay in ignored `eval/data`. [Long-recording input](../reports/asr-v0/long-development.md#two-hours-of-continuous-speech)

```sh
uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 python ops/media/asr_long_dev.py \
  eval/data/asr-long-development/scotus/two-hours.ogg artifacts/asr/parakeet-tdt-0.6b-v2-int8 \
  eval/data/asr-decoder-long-stock --reserved-seconds 7200
PATH="$PWD/eval/data/asr-decoder/ffmpeg:$PATH" \
  uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 python ops/media/asr_long_dev.py \
  eval/data/asr-long-development/scotus/two-hours.ogg artifacts/asr/parakeet-tdt-0.6b-v2-int8 \
  eval/data/asr-decoder-long-fixed --reserved-seconds 7200
uv run python ops/media/asr_decoder_dev.py long eval/data/asr-decoder-long-stock eval/data/asr-decoder-long-fixed
```

### Measure and bind the upload budget

Add `--operations eval/data/asr/operations.json` to the report command when workload measurements are available. Set `inventory_sha256` to the frozen inventory digest. Provide `pricing_as_of` as an ISO date, the `budget_approved` and `retention_reviewed` decisions, `members_covered` for the planned cohort, and `monthly_budget_usd_micros` and `monthly_fixed_usd_micros`. One USD is one million micros. Review retention for the ASR and post-processing services used by the measured pair.

| Evidence | Fields |
| --- | --- |
| `candidates`, keyed by ASR model | Locked `artifact` SHA-256, `two_hour_trial` for the full serving run, and a `workload` measurement |
| `two_hour_trial` | `measurement` set to `serving`, frozen input `audio_sha256`, ISO date `measured_on`, `hardware`, `concurrency`, and Boolean `cold_start` |
| Elapsed seconds in `two_hour_trial` | `transcribing_at_seconds`, `cleaning_at_seconds`, `saving_at_seconds`, and `wall_seconds` through the confirmed saved result |
| `failover` | The `primary` and `fallback` model IDs in tested order, plus a `workload` that includes the primary's failed attempt and fallback recovery |
| Each `workload` | `completed_audio_seconds`, `failed_audio_seconds`, `billed_recognition_seconds`, `concurrency`, measured `monthly_audio_capacity_seconds`, and `llm_tokens` with `uncached_input`, `cached_input` and `output` |
| Each `costs_usd_micros` inside a workload | Total `recognition`, `retries_and_failures`, `glossary`, `worker`, `startup`, `post_processing`, `storage` and `egress` charges |

Use explicit zeroes where the measured workload incurred no charge for a category. Include metered retries and failed attempts in the billable totals. Put shared plan and recurring fixed charges in the monthly fixed amount. Keep billing receipts, recording data and provider agreements alongside the private evaluation files. The release report records the aggregates and digests.

Measure the four elapsed times from the same job submission using one clock. The frozen recording must be in the test split, be at least 7,200 seconds long, and allow the measured hosted processor when applicable. Use the locked configuration and capture the job's transcription, cleanup and saving transitions before checking that the completed transcript can be read. Older files with a standalone `two_hour_wall_seconds` retain their historical measurement. Runtime eligibility requires the structured serving trial.

The scorecard can publish a ranked pair once its candidates have passed the individual gates. Release requires measured failover for that pair, an approved budget and a positive per-member limit. A passing report supplies `monthly_audio_seconds` to signed admission. The optional `MEDIA_MONTHLY_AUDIO_SECONDS` deployment setting can lower it. [Quota calculation](../reports/asr-v0/cost.md#report-derived-upload-allowance)

## Local Cohere INT8 comparison

Acquire and unpack the release named in [the configuration file](cohere-sherpa.json) after checking the archive SHA-256. The evaluator verifies the configuration digest, all four model file hashes and the sherpa-onnx version before model load. This CPU configuration uses English greedy decoding, punctuation, inverse text normalization and four threads. The recognizer returns text. [Model license and card](https://huggingface.co/CohereLabs/cohere-transcribe-03-2026) · [Publisher of the sherpa-onnx export](https://k2-fsa.github.io/sherpa/onnx/cohere_transcribe/pretrained.html)

```powershell
$cohereArtifact = (Get-FileHash eval/asr/cohere-sherpa.json).Hash.ToLowerInvariant()
uv run --with sherpa-onnx==2.0.3 python -m vibechecker_eval.asr infer `
  --inventory eval/data/asr-apptek-five/frozen.json `
  --audio-root eval/data/asr-apptek-five --output eval/data/asr-apptek-five/cohere-int8 `
  --candidate cohere-transcribe-03-2026 --domain local-linux --artifact $cohereArtifact `
  --model-dir artifacts/asr/cohere-transcribe-2b-int8/sherpa-onnx-cohere-transcribe-14-lang-int8-2026-04-01
```

## Local Canary-Qwen Q8 comparison

Verify the weights and native runtime version in [the configuration file](canary-transcribe-cpp.json). The adapter loads the Q8_0 checkpoint with transcribe.cpp 0.4.2 on CPU, checks the native commit, and requests English text. Use four threads and the shared lecture worker VAD. [NVIDIA model and attribution](https://huggingface.co/nvidia/canary-qwen-2.5b) · [Pinned GGUF export](https://huggingface.co/handy-computer/canary-qwen-2.5b-gguf/tree/a4480da236b7d99d7a12186868de021ef4ff5ced)

```powershell
$canaryArtifact = (Get-FileHash eval/asr/canary-transcribe-cpp.json).Hash.ToLowerInvariant()
uv run --with transcribe-cpp==0.4.2 python -m vibechecker_eval.asr infer `
  --inventory eval/data/asr-apptek-five/frozen.json `
  --audio-root eval/data/asr-apptek-five --output eval/data/asr-apptek-five/canary-q8 `
  --candidate canary-qwen-2.5b --artifact $canaryArtifact --domain local-linux `
  --model-dir artifacts/asr/canary-qwen-2.5b-q8
```

## Local Granite and Qwen3 comparison

The [asset manifest](llama-cpp.json) pins the x86-64 Linux llama.cpp runtime archive, IBM's Granite Q8_0 with an F16 audio projector, and ggml-org's Qwen3-ASR Q8_0 with a Q8_0 projector. Acquire the listed files at those revisions. Install the locked workspace and FFmpeg before entering the network-isolated environment. The launcher verifies all three assets for the chosen model, starts an in-memory loopback server with logging disabled, passes the development inventory to `infer`, and stops the server when the comparison ends. Four CPU threads, one slot, deterministic decoding and the 30-second VAD cap apply to both candidates. The saved configuration digest is the `artifact` in `candidate.json`. [IBM model card](https://huggingface.co/ibm-granite/granite-speech-5.0-2b) · [Qwen3-ASR GGUF](https://huggingface.co/ggml-org/Qwen3-ASR-1.7B-GGUF) · [Runtime release](https://github.com/ggml-org/llama.cpp/releases/tag/b12651)

```bash
uv run --offline --no-sync python ops/media/llama_asr_eval.py granite-speech-5.0-2b \
  --model-dir /models/granite-speech-5.0-2b-q8 \
  --runtime-archive /runtime/llama-b12651-bin-ubuntu-x64.tar.gz \
  --inventory eval/data/asr-apptek-five/frozen.json \
  --audio-root eval/data/asr-apptek-five \
  --output eval/data/asr-apptek-five/granite-q8-linux
```

Run Qwen3-ASR with the same inventory and runtime archive, the `qwen3-asr-1.7b` candidate, its own model directory, and a fresh output directory. Both configurations return text. The Granite request adds a keyword list for recordings with an annotated glossary. The five-clip AppTek inventory has no glossary annotations. Word alignment and a glossary comparison on technical lectures still need separate evaluation.

## Local glossary diagnostic

With eSpeak NG 1.51 and FFmpeg available, render the authored technical scripts and topical foils. The script checks exact glossary coverage before writing the WAVs. The generated inventory has two synthetic voice groups, and every row is restricted to local development.

```powershell
uv run python ops/media/asr_glossary_dev.py eval/data/asr-synthetic-glossary
uv run python -m vibechecker_eval.asr freeze eval/data/asr-synthetic-glossary/inventory.json eval/data/asr-synthetic-glossary/frozen.json
```

Run glossary-capable candidates on the frozen inventory using their usual `infer` commands or local model launchers. `infer` automatically runs both arms on recordings with glossary terms. The `dev_glossary` report field records term recall, extra matches and WER. The held-out glossary fields use their own comparison.

The Qwen3 system-message variant uses the pinned Qwen3 weights and the same audio chunker in both arms. The plain arm sends an empty system message. The glossary arm sends the supplied spellings in that message, with audio in the user message. Its development responses contain text. The earlier text-only AppTek run used the multipart transcription endpoint. [Qwen3 context role](https://github.com/QwenLM/Qwen3-ASR/blob/main/qwen_asr/inference/qwen3_asr.py) · [Pinned llama.cpp route](https://github.com/ggml-org/llama.cpp/blob/b12651/tools/server/server-chat.cpp#L720)

```bash
uv run --offline --no-sync python ops/media/llama_asr_eval.py qwen3-asr-1.7b \
  --qwen-system-context --model-dir /models/qwen3-asr-1.7b-q8 \
  --runtime-archive /runtime/llama-b12651-bin-ubuntu-x64.tar.gz \
  --inventory eval/data/asr-synthetic-glossary/frozen.json \
  --audio-root eval/data/asr-synthetic-glossary \
  --output eval/data/asr-synthetic-glossary/qwen3-system-context
```

The matching Qwen3 forced-alignment checkpoint has a separate asset manifest. Verify all eight downloaded files before running a timing experiment. Keep the aligner and its runtime separate in the measured configuration so the report can attribute alignment time. [Alignment file pins](qwen3-forced-aligner.json) · [Publisher checkpoint](https://huggingface.co/Qwen/Qwen3-ForcedAligner-0.6B/tree/c7cbfc2048c462b0d63a45797104fc9db3ad62b7)

Use the publisher's CPU runtime in a separate Python environment. The timing runner checks the saved recognition and input hashes, verifies the aligner files and uses only local assets. It writes aggregate estimates for both arms while keeping recognized text and per-word intervals private.

```powershell
$env:PYTHONPATH = (Resolve-Path 'services/media/src').Path
uv run --offline --no-project --python 3.12 --index https://download.pytorch.org/whl/cpu --with qwen-asr==0.0.6 --with torch==2.9.1 python ops/media/qwen_alignment_dev.py --workspace eval/data/asr-synthetic-glossary --model-dir artifacts/asr/qwen3-forced-aligner-0.6b --output eval/data/asr-synthetic-glossary/qwen3-alignment.json
```

## Local long-recording diagnostics

The [public source register](LICENSES.md) records the pinned Earnings21 sample and the public court audio. For the two-hour trial, take the first 7,200 seconds of the continuous court recording and create a mono Opus upload fixture.

```powershell
ffmpeg -nostdin -i argument.mp3 -t 7200 -vn -ar 16000 -ac 1 -c:a libopus -b:a 24k two-hours.ogg
uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 python ops/media/asr_long_dev.py `
  eval/data/asr-long-development/scotus/two-hours.ogg artifacts/asr/parakeet-tdt-0.6b-v2-int8 `
  eval/data/asr-long-development/scotus/two-hour-run --reserved-seconds 7200
```

The command requires FFmpeg and FFprobe. The [local CPU image](../../ops/media/tts-eval.Dockerfile) also provides these and the pinned runtime. Mount services/media/src at `/media`, the input directories and script read-only, and write results under `eval/data` in the container working directory. Run with `--network none` and record the CPU allotment and the reported artifacts. The command verifies the actual decoded Opus duration, then measures decoding and local recognition with the worker's routines. Omit `--reserved-seconds` for the publisher's WAV file. For the digital silence control, generate 1,200 seconds of 16 kHz mono PCM with FFmpeg's `anullsrc` and pass `--no-vad` so every sample reaches the recognizer. Observations contain transcripts and stay under ignored `eval/data`.

Parakeet v2 uses the first token offset as the word start. It estimates word ends from the last token and one 80 ms encoder frame, bounded by the chunk. Score word timing coverage separately from accuracy against independently verified anchors. The CPU diagnostic measures model initialization, Opus verification and recognition. The release latency gate also needs serving hardware, worker overhead and DeepSeek post-processing.

### Offline post-processing replay

Use the original two-hour Opus fixture and its archived Parakeet `observation.json`. Copy `tokenizer.json` and `chat_template.jinja` from the pinned model into the ignored model directory. The script verifies the SHA-256 digests of all four files, uses a mock HTTP transport and writes only aggregate request sizes. [Pinned DeepSeek model assets](https://huggingface.co/deepseek-ai/DeepSeek-V4.1-Flash-1017/tree/08c8657f02291e11b6f6b63e0e16014f8e748518)

```powershell
$source = 'eval/data/asr-long-development/scotus'
$replay = 'eval/data/asr-long-development/deepseek-request-replay'
uv run --with 'tokenizers==0.23.3' --with 'jinja2==3.1.6' python ops/media/asr_postprocess_replay.py `
  --audio "$source/two-hours.ogg" --observation "$source/two-hour-run/observation.json" `
  --model-dir "$replay/model" --output "$replay/replay.json"
```

The replay verifies Opus with FFmpeg and FFprobe and checks that the encrypted transcript preserves the archived word timings. Choose a fresh output filename on each run. Compare the resulting counts against the tracked development aggregate. Use live API usage and timings for the release budget. [Request replay results](../reports/asr-v0/cost.md#deepseek-request-replay)

### NPTEL long-recording window review

Save the [pinned publisher MP4 and PDF](nptel-review-source.json) under `eval/data/asr-corpora/nptel-long` with the filenames shown in the manifest. Put FFmpeg on `PATH`. The tool verifies both files before extracting the exact first and last 15 minutes of decoded mono audio.

```powershell
New-Item -ItemType Directory -Force eval/data/asr-nptel-long-review
uv run --with pypdf==7.1.1 python -m ops.media.nptel_review_packet `
  eval/data/asr-corpora/nptel-long eval/data/asr-nptel-long-review/listening
```

Open the generated `listen.html` with both WAVs alongside it. The draft includes whole slide sections at the cut points. Trim words outside the windows and correct the text by listening. Mark the beginning and end of each prompted word by ear. The slide markers supply search bands, and the word timing fields start blank.

Save the downloaded review under ignored `eval/data`. This command verifies the packet and audio hashes, requires a timed word from each window, and writes the corrected references with absolute word offsets.

```powershell
uv run --with pypdf==7.1.1 python -m ops.media.nptel_review_packet `
  eval/data/asr-corpora/nptel-long eval/data/asr-nptel-long-review/verified.json `
  --review eval/data/asr-nptel-long-review/nptel-117105079-1-review.json
```

Use the reviewed output for intake once rights, lecturer disjointness and frozen split membership have been confirmed. [Source audit](LICENSES.md#digital-image-processing-long-recording-review) · [Technical evidence](../reports/asr-v0/nptel-long-review.json)

### Earnings21 window review

The pinned catalog links calls through exact normalized names and companies before selecting review recordings. The two longest calls in separate groups outside the earlier development group are `4359732` and `4346923`. Save the [pinned source files](earnings21-review-sources.json) under `eval/data/asr-earnings21-review`, preserving the keys in `paths` as relative filenames. The intake checks every pinned file it uses and verifies both WAV windows contain exactly 14,400,000 samples at 16 kHz. [Publisher repository and revision](https://github.com/revdotcom/speech-datasets/tree/c05ab6fd8b4b627d123c922a22a39e993dd37635/earnings21)

```powershell
$earningsReview = 'eval/data/asr-earnings21-review'
$pinned = Get-Content -Raw eval/asr/earnings21-review-sources.json | ConvertFrom-Json
$base = 'https://raw.githubusercontent.com/revdotcom/speech-datasets/' + $pinned.revision + '/earnings21/'
foreach ($entry in $pinned.paths.PSObject.Properties) {
  $destination = Join-Path $earningsReview $entry.Name
  New-Item -ItemType Directory (Split-Path -Parent $destination) -Force | Out-Null
  if (!(Test-Path -LiteralPath $destination)) {
    Invoke-WebRequest -Uri ($base + $entry.Value.publisher_path) -OutFile $destination
  }
}
uv run python -m ops.media.earnings21_review $earningsReview 4359732 "$earningsReview/listening-4359732"
uv run python -m ops.media.earnings21_review $earningsReview 4346923 "$earningsReview/listening-4346923"
```

Open each offline `listen.html` with its WAVs alongside it. Correct the human transcript draft against both full windows. The prompt only shows a 45-second search band, and each timing field starts blank. Save the browser's review JSON under `eval/data` and pass it to the same command with `--review` and a fresh output JSON filename. The export binds the corrected references and absolute word times to the call and packet hashes. Confirm audio rights, speaker links and formal held-out membership before scoring. The two-hour latency run requires its own continuous recording. [Technical evidence](../reports/asr-v0/earnings21-window-review.json)

### Earnings22 window review

The ignored `eval/data/asr-earnings22-review` folder contains the publisher MP3, original human reference, separate machine alignment and two WAV windows. `review.json` records the exact source and window digests. Decode the pinned MP3 as contiguous signed 16-bit mono PCM at 16 kHz and use the first and last 14,400,000 samples to reproduce the windows. The timeline starts at sample 0 and ends at sample 118,512,745 exclusive. The JSON timings in each window are relative to its first sample. Correct the text and the boundary tokens against the audio, then record independently checked anchors on the full-recording timeline. [Source, license and coverage](LICENSES.md#earnings22-two-hour-review-intake)

### NIST Handbook 133 technical lecture review

Save the publisher's 360p rendition as `nist-handbook-133-360p.mp4`. Follow the English subtitles playlist in the HLS master and save its 26 WebVTT fragments in order as `caption-000.vtt` through `caption-025.vtt`. The intake checks the rendition digest and the SHA-256 of the concatenated fragment digests before decoding. Use FFmpeg with the libopus encoder and FFprobe on `PATH`. [NIST webinar](https://www.nist.gov/video/overview-nist-handbook-133-checking-net-contents-packaged-goods) · [360p rendition](https://cdnsecakmi.kaltura.com/p/684682/sp/68468200/playManifest/entryId/1_ld94m7t8/format/url/protocol/https/flavorParamId/487041/video.mp4) · [HLS master](https://cdnsecakmi.kaltura.com/p/684682/sp/68468200/playManifest/entryId/1_ld94m7t8/format/applehttp/protocol/https/a.m3u8)

```powershell
uv run python ops/media/nist_lecture_review.py eval/data/asr-corpora/nist-handbook-133 eval/data/asr-nist-handbook-133-upload-review
```

`review.json` pairs exact 15-minute WAVs with publisher captions on the source timeline. Use `first` and `last` for the full lecture, or `first` and `upload_last` for the exact two-hour 24 kbps Opus upload. The latter window spans 105:00–120:00 in the source PCM. Use `start_sample` to convert a window-relative label to the source timeline. Listen to each window to verify verbatim references and annotate independent word timings, including the cues flagged at the cut points. All media and reference text stay under ignored `eval/data`. [Source terms and aggregate evidence](LICENSES.md#nist-handbook-133-technical-lecture)

Create an offline listening packet from the two-hour review bundle. Open `listen.html` from the generated folder with its two WAVs alongside it. The form starts with the publisher's captions and one word prompt per 45-second band where a complete caption provides an unambiguous prompt. Clip-relative times are blank for the independent listener. The form can download a draft and reload it later.

```powershell
uv run python -m ops.media.nist_review_packet `
  eval/data/asr-nist-handbook-133-upload-review eval/data/asr-nist-handbook-133-listening
```

After human review, save the downloaded JSON under `eval/data`. The command below checks the packet and audio digests, reviewer confirmation, complete prompt dispositions and bounded word intervals. It converts the labels to offsets in the two-hour upload and exports the two corrected references with the anchor list. The export supplies review evidence. Formal source admission and the frozen evaluation still use RFC 007.

```powershell
uv run python -m ops.media.nist_review_packet `
  eval/data/asr-nist-handbook-133-upload-review eval/data/nist-reviewed-reference-windows.json `
  --review eval/data/nist-lecture-review.json
```

Use the pinned Parakeet INT8 weights to replay upload verification, chunking and recognition for the two-hour excerpt. The output contains private predictions. This command covers local ASR runtime and word timestamp coverage. The release runtime also needs measurements for post-processing and the serving infrastructure.

```powershell
uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 python ops/media/asr_long_dev.py `
  eval/data/asr-nist-handbook-133-upload-review/lecture-first-two-hours.ogg `
  artifacts/asr/parakeet-tdt-0.6b-v2-int8 eval/data/asr-nist-handbook-133-parakeet-dev `
  --reserved-seconds 7200 --threads 2
```

The cue comparison uses that run's exact `observation.json`, the original Opus bytes and the pinned review bundle. Use the FFmpeg 9.0.2 Gyan build from the native run and cache the Python dependencies for the offline command. The runner checks the hashes, decodes the upload with VAD disabled and writes word counts, cue agreement and elapsed alignment time. [Fixed selection and scoring](../../docs/rfcs/007-speech-recognition.md#revision-10--word-timing-on-a-technical-lecture)

```powershell
$env:PYTHONPATH = (Resolve-Path 'services/media/src').Path
uv run --offline --no-project --python 3.12 --index https://download.pytorch.org/whl/cpu `
  --with qwen-asr==0.0.6 --with torch==2.9.1 --with webrtcvad-wheels==2.0.14.post1 `
  python -m ops.media.qwen_nist_cues_dev `
  --source eval/data/asr-nist-handbook-133-upload-review `
  --observation eval/data/asr-nist-handbook-133-parakeet-dev/observation.json `
  --model-dir artifacts/asr/qwen3-forced-aligner-0.6b `
  --output eval/data/asr-nist-handbook-133-upload-review/qwen-cue-agreement.json
```

Run that same pinned fixture through the lecture worker to measure local decoding, recognition, request construction and encrypted result handling together. HTTP doubles handle the queue, Storage and post-processing. The replay checks the lease identity, ordered stages, saved transcript and deletion request, then writes aggregate development timings. [Pinned DeepSeek tokenizer files](../reports/asr-v0/cost.md#deepseek-request-replay)

```powershell
uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 -m ops.media.asr_worker_replay `
  --audio eval/data/asr-nist-handbook-133-upload-review/lecture-first-two-hours.ogg `
  --model-dir artifacts/asr/parakeet-tdt-0.6b-v2-int8 `
  --deepseek-model-dir eval/data/asr-long-development/deepseek-request-replay/model `
  --output eval/data/asr-nist-handbook-133-worker-replay.json
```

### Compare the Silero speech detector locally

Save `silero_vad.onnx` from the pinned Silero v6.2.2 revision under ignored `eval/data`. The command verifies its SHA-256 and loads ONNX Runtime on one CPU thread for speech detection. It keeps the worker's 300 ms padding and 30-second chunk cap. The probability check uses 0.50 to enter speech and 0.35 to remain in speech. The model receives 32 ms windows with recurrent state and context. Each 20 ms worker frame uses the latest completed model window. [Pinned model](https://github.com/snakers4/silero-vad/blob/60b7ffa243625ebdc1070275a29f18c87843786a/src/silero_vad/data/silero_vad.onnx) · [MIT license](https://github.com/snakers4/silero-vad/blob/60b7ffa243625ebdc1070275a29f18c87843786a/LICENSE)

```powershell
uv run --with 'onnx-asr[cpu]==0.12.0' --with onnxruntime==1.32.0 -m ops.media.asr_silero_dev `
  eval/data/asr-nist-handbook-133-upload-review/lecture-first-two-hours.ogg `
  artifacts/asr/parakeet-tdt-0.6b-v2-int8 eval/data/silero_vad.onnx `
  eval/data/asr-nist-handbook-133-silero-dev --reserved-seconds 7200
```

Compare the resulting `configuration.json`, `vad-profile.json` and local observations against the WebRTC replay on the same upload. Run the candidate with the same decoder and Parakeet checkpoint hashes. Keep transcripts, audio and word-level outcomes under ignored `eval/data`.

Pass `--trailing-silence-ms 600` to test the longer end-of-speech pause with a fresh output directory. The 300 ms pre-roll stays fixed in that comparison.

## Local non-speech diagnostic

Generate and freeze the forty WAVs with the workspace's NumPy and SciPy versions before running recognition. The bank covers equal lengths of shaped hiss, 50 Hz hum, 60 Hz hum and slowly varying ventilation-like noise.

```powershell
uv run python ops/media/asr_noise_dev.py eval/data/asr-synthetic-nonspeech
uv run python -m vibechecker_eval.asr freeze eval/data/asr-synthetic-nonspeech/inventory.json eval/data/asr-synthetic-nonspeech/frozen.json
```

Use the local runtime capture and `infer` commands with this inventory. The silence record type sends each 30-second clip directly to the recognizer with VAD bypassed. Summarize normalized words with `asr_metrics.silence` and count input seconds only for completed observations. Keep the development manifest and all predictions under ignored `eval/data`.

## BUT ReverbDB room tone review

Download the first 128 MiB of the university's June 2019 RIR-only tarball. The review command validates the exact prefix and extracts 26 selected one-minute mono files from microphone 01. It keeps the original samples and records the SHA-256 of each file and its decoded PCM. The review and recordings stay under ignored `eval/data`. [Publisher archive and CC BY 4.0 license](https://speech.fit.vut.cz/software/but-speech-fit-reverb-database)

```powershell
$roomReview = 'eval/data/asr-but-reverb-review'
New-Item -ItemType Directory -Path $roomReview -Force | Out-Null
$roomArchive = 'https://merlin.fit.vutbr.cz/ReverbDB/BUT_ReverbDB_rel_19_06_RIR-Only.tgz'
$roomPrefix = Join-Path $roomReview 'rir-only-first-128m.tgz'
$roomHeaders = @{ Range = 'bytes=0-134217727'; 'If-Match' = '"22ad5de1d-58a92c6c861a7"' }
$roomResponse = Invoke-WebRequest -Uri $roomArchive -Headers $roomHeaders -OutFile $roomPrefix -PassThru
if ($roomResponse.StatusCode -ne 206) { throw 'Expected a partial archive response' }
uv run python -m ops.media.but_room_tone_review $roomPrefix (Join-Path $roomReview 'room-tone')
```

The private `review.json` identifies each WAV. After listening to a clip, fill in `room_tone_confirmed`, `contains_speech_or_music` and `reviewer`. The WebRTC VAD flags passages to check first. Export the reviewed clips for the comparison inventory with the command below. The export checks the pinned sheet and audio hashes, carries the room and session links, and leaves hosted permissions empty. Use `eval/data` as the common audio root when combining it with other sources. The seeded split needs another independent silence group to assign held-out room tone. [Source audit](LICENSES.md#but-reverbdb-room-tone) · [Partitioning protocol](../../docs/rfcs/007-speech-recognition.md#revision-2--recorded-room-tone-intake)

```powershell
uv run python -m ops.media.but_room_tone_review --admit-reviewed `
  eval/data/asr-but-reverb-review/room-tone/review.json eval/data/asr-but-reverb-review/inventory.json
```

Generate an offline listening page beside the staged sheet. Open `listen.html` locally, listen to each recording and save the downloaded JSON beside the original sheet. Pass the downloaded file to `--admit-reviewed`. To continue a saved review, generate a page from its JSON with `--output` pointing to a fresh HTML filename in the same directory.

```powershell
uv run python -m ops.media.room_tone_listen eval/data/asr-but-reverb-review/room-tone/review.json
```

## BUT ReverbDB lecture room review

The E112 and D105 selection uses microphone 01 in the two lecture rooms. It stages 16 one-minute publisher files from E112 and 30 from D105, including captures from the two dates represented in D105. Download the first 4 GiB of the same publisher archive if the local prefix is unavailable. A repeat must match the pinned prefix and review hashes. Open the offline listening page and save the review beside the staged sheet before exporting. [Publisher room descriptions and license](https://speech.fit.vut.cz/software/but-speech-fit-reverb-database) · [Review evidence](../reports/asr-v0/but-lecture-room-tone-review.json)

```powershell
$roomRoot = 'eval/data/asr-but-reverb-review'
$roomPrefix = Join-Path $roomRoot 'rir-only-first-4096m.tgz'
$roomArchive = 'https://merlin.fit.vutbr.cz/ReverbDB/BUT_ReverbDB_rel_19_06_RIR-Only.tgz'
curl.exe --fail --location --range 0-4294967295 -H 'If-Match: "22ad5de1d-58a92c6c861a7"' --output $roomPrefix $roomArchive
uv run python -m ops.media.but_room_tone_review --lecture-rooms $roomPrefix (Join-Path $roomRoot 'lecture-rooms')
uv run python -m ops.media.room_tone_listen (Join-Path $roomRoot 'lecture-rooms/review.json')
uv run python -m ops.media.but_room_tone_review --lecture-rooms --admit-reviewed `
  (Join-Path $roomRoot 'lecture-rooms/room-tone-reviewed.json') (Join-Path $roomRoot 'lecture-rooms/inventory.json')
```

## DEMAND indoor room tone review

Download `DKITCHEN_16k.zip`, `DLIVING_16k.zip`, `DWASHING_16k.zip` and `OOFFICE_16k.zip` from the publisher and save them under `eval/data/asr-corpora/demand`. The stage verifies the archive checksums and prepares exactly five one-minute clips per environment from channel 01 with no level changes. Use the listening page as above and export from the saved sheet. Only approved clips enter the inventory. Use `eval/data` as the audio root and merge reviewed inventories before freezing. Check the real test split for at least 20 minutes of accepted silence. [Publisher downloads](https://zenodo.org/records/1227121) · [Protocol revision](../../docs/rfcs/007-speech-recognition.md#revision-4--additional-indoor-room-tone)

```powershell
uv run python -m ops.media.demand_room_tone_review eval/data/asr-corpora/demand eval/data/asr-demand-room-tone-review
uv run python -m ops.media.room_tone_listen eval/data/asr-demand-room-tone-review/review.json
uv run python -m ops.media.demand_room_tone_review --admit-reviewed `
  eval/data/asr-demand-room-tone-review/room-tone-reviewed.json eval/data/asr-demand-room-tone-review/inventory.json
```

## Whisper large-v3 on Apple Metal

On Apple Silicon, install FFmpeg and download `config.json` and `weights.npz` at the revision in the configuration. The script verifies both asset hashes and the original AppTek inventory or court Opus hash. It uses the lecture worker's decoder and VAD, greedy English recognition, FP16 and native word timestamps. Keep the model and inputs in ignored directories. [Pinned configuration](whisper-mlx.json) · [MLX Whisper implementation](https://github.com/ml-explore/mlx-examples/tree/main/whisper)

```bash
uv run --with mlx-whisper==0.4.3 --with mlx==0.32.4 --with numpy==2.5.5 --with numba==0.68.1 \
  python ops/media/asr_whisper_mlx_dev.py --model-dir artifacts/asr/whisper-large-v3-mlx \
  --apptek-inventory eval/data/asr-apptek-five/frozen.json \
  --output eval/data/asr-whisper-mlx-dev/apptek-metal.json
```

Use `--court-opus eval/data/asr-long-development/scotus/two-hours.ogg` with a fresh output to measure decoding and recognition over the continuous fixture. The script writes aggregate measurements only. It loads weights locally and uses no hosted processor. The AppTek results use one group per slice. Compare them with the earlier CPU result as two development configurations. CUDA parity requires the matched frozen comparison.

### Matched Metal and CUDA comparison

Pin the inventory SHA-256 and select the split before capture. Use the same frozen inventory, source audio, checkpoint, and checkout on both hosts. Put the matched FFmpeg build on `PATH`. The capture fingerprints the signed 16-bit PCM and offset of every chunk the recognizer receives. It verifies each source file and the weights before inference. Both accelerators use the same MLX Whisper FP16 implementation with English greedy decoding at temperature zero and native word timestamps. [Pinned MLX checkpoint](https://huggingface.co/mlx-community/whisper-large-v3-mlx/tree/49e6aa286ad60c14352c404340ded53710378a11) · [MLX CUDA requirements](https://ml-explore.github.io/mlx/build/html/install.html#cuda)

```bash
# M6
uv run --with mlx-whisper==0.4.3 --with mlx==0.32.4 --with numpy==2.5.5 \
  --with numba==0.68.1 --with scipy==1.18.1 --with tiktoken==0.14.0 \
  python -m ops.media.asr_whisper_parity capture --backend metal \
  --model-dir artifacts/asr/whisper-large-v3-mlx --split test \
  --inventory eval/data/asr/frozen.json --inventory-sha256 "$INVENTORY_SHA256" \
  --output eval/data/asr/whisper-metal.json

# Linux with an NVIDIA GPU and a CUDA 13-compatible driver
uv run --with mlx-whisper==0.4.3 --with 'mlx[cuda13]==0.32.4' --with numpy==2.5.5 \
  --with numba==0.68.1 --with scipy==1.18.1 --with tiktoken==0.14.0 \
  python -m ops.media.asr_whisper_parity capture --backend cuda \
  --model-dir artifacts/asr/whisper-large-v3-mlx --split test \
  --inventory eval/data/asr/frozen.json --inventory-sha256 "$INVENTORY_SHA256" \
  --output eval/data/asr/whisper-cuda.json

uv run python -m ops.media.asr_whisper_parity compare \
  --metal eval/data/asr/whisper-metal.json --other eval/data/asr/whisper-cuda.json \
  --split test --inventory eval/data/asr/frozen.json --inventory-sha256 "$INVENTORY_SHA256" \
  --output eval/data/asr/whisper-parity.json
```

The comparison requires identical PCM on every recording. The pooled WER gap must be at most 1 percentage point and every accent and source gap at most 2 points. Both backends must pass long-form timing coverage, anchor accuracy and end-to-start WER drift. Inspect `passed` and `missing_evidence` in the aggregate report. Captures contain per-recording hypotheses and word times. Keep them under ignored `eval/data` and share only the aggregate report.

Use `--split dev` and `--backend cpu` for a local diagnostic with `faster-whisper==1.2.1` and `ctranslate2==4.9.1`. The CPU control uses FP32 and greedy decoding. The CTranslate2 serving profile uses INT8 with beam search and has its own evidence requirements. [Pinned CTranslate2 checkpoint](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478)

## Parakeet TDT 0.6B v2 on Apple Metal

Download `config.json`, `model.safetensors` and `tokenizer.model` from the pinned conversion. Put the matched FFmpeg build on `PATH`. The measurement verifies the weight files and the frozen AppTek development inventory. It feeds the shared worker's chunks into the FP32 MLX model with greedy decoding and reconstructs word times from the emitted token starts using the same 80 ms stride as the ONNX adapter. [Pinned Parakeet MLX conversion](https://huggingface.co/mlx-community/parakeet-tdt-0.6b-v2/tree/8ae155301e23d820d82aa60d24817c900e69e487) · [Parakeet MLX runtime](https://github.com/senstella/parakeet-mlx)

```bash
uv run --with parakeet-mlx==0.7.0 --with mlx==0.32.4 --with numpy==2.5.5 \
  python -m ops.media.asr_parakeet_mlx_dev --model-dir artifacts/asr/parakeet-tdt-0.6b-v2-mlx \
  --apptek-inventory eval/data/asr-apptek-five/frozen.json \
  --output eval/data/asr-apptek-five/parakeet-metal.json
```

For the continuous recording, use `--court-opus eval/data/asr-long-development/scotus/two-hours.ogg` in place of `--apptek-inventory`, and choose a fresh output. The run verifies the decoded duration and measures timing coverage over the full two hours.

## SOV-Transcribe-1 on Apple Metal

The development configuration uses the TypeWhisper 4-bit conversion of Salesforce SOV-Transcribe-1. Its decoder uses 4-bit affine weights with group size 64, its audio encoder and projector use BF16, and its expert routers use FP32. The shared worker supplies 16 kHz mono chunks. The glossary diagnostic sends contextual vocabulary only in the biased arm. This port emits text without native word timestamps. [Pinned conversion and license](https://huggingface.co/TypeWhisper/SOV-Transcribe-1-4bit/tree/eb6a7fe512832ef16e6c5e83e6904540ec601618) · [Pinned MLX Audio port](https://github.com/Neywa-Labs/mlx-audio/tree/19c519a3ed4581e82217fef8c492deb3e3b9dead/mlx_audio/stt/models/sovereignai_transcribe)

Run on an M6 with sufficient memory for the 15.6 GB checkpoint and inference buffers. Put the matched FFmpeg build on `PATH`. Download the assets at the exact revision in [the configuration](sov-mlx.json). The benchmark verifies each file and the installed MLX Audio Python source before opening the model.

```bash
uv run --with 'mlx-audio @ git+https://github.com/Neywa-Labs/mlx-audio.git@19c519a3ed4581e82217fef8c492deb3e3b9dead' \
  --with mlx==0.32.4 --with numpy==2.5.5 \
  --with scipy==1.18.1 --with transformers==5.24.0 --with tokenizers==0.23.3 --with jinja2==3.1.6 \
  python -m ops.media.asr_sov_mlx_dev --suite apptek \
  --inventory eval/data/asr-apptek-five/frozen.json --model-dir artifacts/asr/sov-transcribe-1-mlx \
  --output eval/data/asr-sov-mlx-dev/apptek
```

For paired glossary recall and false insertions, repeat with `--suite glossary`, `--inventory eval/data/asr-synthetic-glossary/frozen.json` and a fresh output. Both outputs include an aggregate report and a private prediction file. The evaluator keeps all per-recording output under ignored `eval/data`.

## Nemotron 3.5 Transcribe on Apple Metal

The development configuration uses NVIDIA's NVFP4 checkpoint and the embedded CTC alignment tokenizer. It retains the checkpoint's native word timing head. Greedy decoding uses the ASR task, one shared worker audio chunk at a time and the same settings for both glossary arms. The runner counts matched normalized hypothesis words with native timing and checks timestamps against the recording timeline. These measures characterize coverage and need independent anchors to establish accuracy. [Pinned NVIDIA checkpoint](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-NVFP4/tree/66c6adc4020179567074d0399cda2a4eeb2bb347) · [OpenMDW-1.1 terms](https://openmdw.ai/license/1-1/) · [MLX Audio word timing](https://github.com/Neywa-Labs/mlx-audio/blob/19c519a3ed4581e82217fef8c492deb3e3b9dead/mlx_audio/stt/models/nemotron_transcribe/README.md#word-timestamps-and-speculative-decoding)

Download the files listed in [the configuration](nemotron-mlx.json) at the pinned revision and use the matched FFmpeg build on `PATH`. The runner caps MLX allocations at 24 GiB and records peak memory. Native timing uses the supplied CTC model and SentencePiece tokenizer. Early-access conversions that omit these files cannot be used for this configuration. [Checkpoint compatibility](https://github.com/Neywa-Labs/mlx-audio/blob/19c519a3ed4581e82217fef8c492deb3e3b9dead/mlx_audio/stt/models/nemotron_transcribe/README.md#supported-checkpoints)

```bash
uv run --with 'mlx-audio @ git+https://github.com/Neywa-Labs/mlx-audio.git@19c519a3ed4581e82217fef8c492deb3e3b9dead' \
  --with mlx==0.32.4 --with numpy==2.5.5 --with scipy==1.18.1 --with transformers==5.24.0 \
  --with tokenizers==0.23.3 --with jinja2==3.1.6 --with safetensors==0.8.0 --with sentencepiece==0.2.3 \
  python -m ops.media.asr_nemotron_mlx_dev --suite apptek \
  --inventory eval/data/asr-apptek-five/frozen.json --model-dir artifacts/asr/nemotron-transcribe-nvfp4 \
  --output eval/data/asr-nemotron-mlx-dev/apptek
```

Repeat with the frozen synthetic glossary inventory and `--suite glossary` for the paired recall and false-match trial. Keep the predictions below ignored `eval/data`.

## Nemotron 3.5 Transcribe CPU preflight

The official IQ4_NL GGUF decoder and F16 encoder retain the native CTC word timing head. This one-recording capacity check uses authored synthetic speech and reads no benchmark reference. It exercises a distinct CPU configuration and records only aggregate timing and memory. The container limits the load to four CPUs and 11 GiB, with no network or swap allowance. [Pinned configuration](nemotron-gguf-cpu.json) · [NVIDIA checkpoint](https://huggingface.co/nvidia/NVIDIA-Nemotron-3.5-Transcribe-30B-A4B-GGUF/tree/cbd72f20b96fab06e8106dba70408210fd789794) · [NeMo-Speech.cpp v0.3.0](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.0)

Place the pinned GGUF files and license under `eval/data/nemotron-gguf-cpu/weights` and the vendor archive under `eval/data/nemotron-gguf-cpu/runtime`. From the repository root, run the probe in the pinned local Python 3.12 evaluation image. The probe verifies the archive, model and audio SHA-256 values before starting inference.

```powershell
$nemotronCpu = (Get-Content -Raw eval/asr/nemotron-gguf-cpu.json | ConvertFrom-Json).runtime
docker run --rm --network none --cpus $nemotronCpu.cpu_limit `
  --memory $nemotronCpu.memory_limit_bytes --memory-swap $nemotronCpu.memory_limit_bytes `
  --mount "type=bind,source=$($PWD.Path)/ops/media/asr_nemotron_gguf_preflight.py,target=/preflight.py,readonly" `
  --mount "type=bind,source=$($PWD.Path)/eval/asr/nemotron-gguf-cpu.json,target=/configuration.json,readonly" `
  --mount "type=bind,source=$($PWD.Path)/eval/data/asr-smoke/synthetic.wav,target=/synthetic.wav,readonly" `
  --mount "type=bind,source=$($PWD.Path)/eval/data/nemotron-gguf-cpu,target=/assets,readonly" `
  $nemotronCpu.container_image python /preflight.py `
  --configuration /configuration.json --assets /assets --audio /synthetic.wav
```
