# ASR evaluation

Run from the repository root on Python 3.12 with FFmpeg on `PATH`. The protocol and acceptance criteria are in [RFC 007](../../docs/rfcs/007-speech-recognition.md). [Source rights](LICENSES.md) lists the public corpora and the access checks for each.

## Freeze the inventory

Place a JSON array of recording models under ignored `eval/data/`. Each record has an opaque `id`, `source`, relative `audio`, `audio_sha256`, linked `speakers` and `session`, length in `seconds`, and a human `reference`. Add documented `accent` and preselected `terms` as appropriate. Use `kind: "silence"` with an empty reference for non-speech controls. For `kind: "long"`, include `first_reference`, `last_reference` and timed `anchors`. Recordings permit only the processor IDs listed in `allowed_hosted`.

```powershell
uv run python -m vibechecker_eval.asr freeze eval/data/asr/intake.json eval/data/asr/frozen.json
```

The freezing command assigns entire speaker/session groups to one split and prints the inventory SHA-256. Save the source revision, rights decisions and configuration digest with the run. Keep all content and per-recording output inside the ignored data directory.

Run `uv run python ops/media/apptek_dev.py` to fetch one excerpt per accent from a pinned AppTek revision. Freeze `eval/data/asr-apptek-five/inventory.json` to examine speech recognition and timing before assembling the larger evaluation. This set is for development.

## Record model evidence

`infer` supports `scribe-v3`, `assemblyai-stt-3.7`, `deepseek-asr`, `whisper-large-v3` and `parakeet-tdt-0.6b-v2`. The local candidates use the media package's `whisper` and `parakeet` extras. Download the pinned [Systran Whisper large-v3 conversion](https://huggingface.co/Systran/faster-whisper-large-v3/tree/edaa852ec7e145841d8ffdb056a99866b5f0a478) or the [Parakeet int8 ONNX weights](https://huggingface.co/istupakov/parakeet-tdt-0.6b-v2-onnx/tree/0bbb45a3365852604aef28b538a8f066f4ccaa85) and pass the local directory with `--model-dir`. The hosted paths read their credentials from the environment or the ignored root `.env.local`. The evaluator verifies the checksum of every selected audio file and processor permission before an API call.

Provide the SHA-256 of the candidate configuration with `--artifact` and its failure domain with `--domain`. Lock the held-out shortlist as a JSON object with `inventory_sha256` and `artifacts`, a mapping from candidate ID to configuration SHA-256. `infer --split test` and `infer --split prospective` check this lock. The default `--split dev` allows model and process checks while the held-out cohorts are being assembled.

For a recoverable interruption, use a new `--output` directory and specify the earlier candidate directory with `--retry-from`. The inventory and configuration hashes must match. Successful recording and arm pairs from the earlier output are skipped on retry. Include both directories in the report.

For other recognizers, write `predictions.jsonl` records containing `id`, `arm` (`plain` or `glossary`), `text`, wall-clock `seconds` and optional `words` (`text`, `start_ms`, `end_ms`). Place `candidate.json` alongside it with `id`, `artifact`, `domain`, a boolean `glossary`, and `predictions_file`, the SHA-256 of the exact JSONL file. The report combines multiple directories for the same candidate when their configurations agree and their recording/arm keys are distinct. Cost and latency evidence may add `cost_per_hour`, `cost_reviewed` and `serving_runtime_seconds` after review.

```powershell
uv run python -m vibechecker_eval.asr report --inventory eval/data/asr/frozen.json `
  --predictions eval/data/asr/whisper-dev eval/data/asr/whisper-test `
  --shortlist eval/data/asr/shortlist.json --enforce
```

The command writes aggregate JSON and Markdown. `--enforce` returns a failure status until the release gates have a passing primary and fallback in independent domains. Development, source and held-out statistics use distinct fields.
