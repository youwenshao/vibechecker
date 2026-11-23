# Frozen narration scripts

Frozen on 24 November 2026 for [RFC-008](../../docs/rfcs/008-narrated-study-videos.md), before comparing models on these scripts. The earlier Fourier-transform clip was a separate engineering probe.

[scripts.json](scripts.json) contains 24 original English scripts. Development and held-out sets each contain four mathematics, four computing and four science scripts. Each script has a distinct concept identifier. Use the development set for settings and diagnostics, then freeze the configurations before collecting scores on the held-out set. The English bank matches the language of the Phase 3 recognizer.

The first string in each term group is the exact spoken reference. The rest are acceptable transcription variants. Freeze the spelling alternatives with the scripts and report any cases that the recognizer cannot distinguish. The UTF-8 SHA-256 with LF line endings is b7c3a309b9d6a1da68e7a26eaf107189a5f87409228462a2a6ece383c198414c.

The scripts were written for this evaluation. They contain no lecture recordings, extracted transcript text or participant information. Keep audio, the mapping from blind IDs to models, and per-listener responses in private evaluation storage.

## Development measurements

Run from the repository root. The synthesis driver checks the frozen script hash, records the model and settings, and leaves an interrupted attempt for manual review. It does not repeat an attempt automatically.

    uv run python -m vibechecker_eval.tts_dev eleven_v4
    uv run python -m vibechecker_eval.tts_dev eleven_flash_v2_5
    uv run --with websockets==17.4 python -m vibechecker_eval.tts_dev eleven_v4_turbo

The ElevenLabs driver checks the available included balance and that usage extension is disabled. For Kokoro, acquire the INT8 v1.0 ONNX model and the matching v1.0 voice bundle from the pinned model release. The driver verifies both digests before synthesis. For Magpie, use the checksum-verified CPU build of NeMo-Speech.cpp 0.3.0. Run its pull command for the pinned model, tokenizer and codec, then run synthesis with network access disabled. [Kokoro model release](https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.1) · [NeMo-Speech.cpp v0.3.0](https://github.com/NVIDIA/NeMo-Speech.cpp/releases/tag/v0.3.0)

    uv run python -m vibechecker_eval.tts_dev kokoro-onnx-int8 --kokoro-assets artifacts/tts/kokoro
    uv run python -m vibechecker_eval.tts_dev magpie-nemo-f16 --magpie-executable /path/to/nemo-speech
    uv run python -m vibechecker_eval.tts_metrics score --asr-assets artifacts/asr/parakeet-tdt-0.6b-v2-int8 --output eval/data/tts-v0/aggregate.json

The local commands require FFmpeg, FFprobe and the CPU packages pinned in [tts-eval.Dockerfile](../../ops/media/tts-eval.Dockerfile). To use that image, build from the repository root and mount services/media/src at `/media` and eval/src at `/eval-src`. Mount the script bank and model files read-only and the ignored measurements directory with write access. Run the same modules with `python -m` inside the container and give the mounted paths as arguments. The scoring command uses provisional local Parakeet. It normalizes playback copies to mono PCM at 24 kHz with a common loudness target. Scores count exact normalized phrase matches, treating equivalent spellings at the same location as one match.

## Blind development pilot

    uv run python -m vibechecker_eval.tts_metrics prepare-listening --output eval/data/tts-v0/blind-development
    uv run python -m vibechecker_eval.tts_metrics score-listening --private-map eval/data/tts-v0/blind-development/private-map.json --ratings /private/ratings-01.csv --output eval/data/tts-v0/blind-development/aggregates.json

Give consented participants one of the offline HTML forms and its audio files from the listener folder, rotating forms. Keep the private map separate. Each form assigns one pair to each script. Across all forms every script is compared for every candidate pair, with positions A and B balanced within each pair. The forms accept an assigned code, preference or tie, and two clarity scores. They export a local CSV. The scorer rejects duplicate participant-task rows and produces tie-weighted preference with crossed listener/script bootstrap intervals where both dimensions have coverage. It reports aggregates only.
