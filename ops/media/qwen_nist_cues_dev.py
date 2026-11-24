"""Compare native Parakeet and Qwen3 alignment on the same NIST lecture words."""

import argparse
import json
import subprocess
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from hashlib import sha256
from importlib.metadata import version
from pathlib import Path
from time import perf_counter

from vibechecker_media.audio import SAMPLE_RATE, AudioChunk, AudioError, audio_chunks
from vibechecker_media.text import normalized_words

from ops.media.qwen_alignment_dev import PACKAGES, PINS, THREADS, digest, load_aligner

UPLOAD = "00b986de0291d617dabc8317c8e30c55292d1889ef112d2104b01cc9b83baf7f"
REVIEW = "7408ac24a74388360f3b9763acac7db4fc541c1328372d6d89c28009f0cc725e"
OBSERVATION = "1f2f43da94d0a421ceb377c4f19ab6f18c9414371751e9f6e7e4a72b09b06df5"
WINDOWS = {"first": 0, "upload_last": 6_300_000}
OFFSETS_MS = range(60_000, 811_000, 150_000)
CLIP_MS = 30_000
TOLERANCE_MS = 250
DECODER_PREFIX = "ffmpeg version 9.0.2-full_build-www.gyan.dev "

type Interval = tuple[int, int]


@dataclass(frozen=True, repr=False)
class Word:
    text: str
    interval: Interval | None


def tokens(text: str, interval: Interval) -> list[Word]:
    words = normalized_words(text)
    usable = interval[0] < interval[1] and len(words) == 1
    return [Word(word, interval if usable else None) for word in words]


def matches(reference: list[Word], hypothesis: list[Word]):
    blocks = SequenceMatcher(
        None, [word.text for word in reference], [word.text for word in hypothesis], autojunk=False
    ).get_matching_blocks()
    for block in blocks:
        for index in range(block.size):
            yield block.a + index, block.b + index


def cue_agreement(
    captions: list[Word], native: list[Word], aligned: list[Word], bounds: Interval
) -> Counter:
    assigned = {i: aligned[j].interval for i, j in matches(native, aligned)}
    counts: Counter = Counter()
    for i, j in matches(captions, native):
        cue = captions[i].interval
        if cue is None or not bounds[0] <= cue[0] < cue[1] <= bounds[1]:
            continue
        counts["matched_caption_words"] += 1
        baseline, updated = native[j].interval, assigned.get(j)
        contained = []
        for name, prediction in (("native", baseline), ("aligned", updated)):
            within = prediction is not None and (
                cue[0] - TOLERANCE_MS <= prediction[0] <= prediction[1] <= cue[1] + TOLERANCE_MS
            )
            counts[f"{name}_timed"] += prediction is not None
            counts[f"{name}_within_cue"] += within
            contained.append(within)
        if baseline is not None and updated is not None:
            counts["paired_timed"] += 1
            counts["paired_native_within_cue"] += contained[0]
            counts["paired_aligned_within_cue"] += contained[1]
            counts["aligned_entered_cue"] += not contained[0] and contained[1]
            counts["aligned_left_cue"] += contained[0] and not contained[1]
    return counts


def measure(chunk: AudioChunk, cues: list[dict], words: list[dict], aligner) -> dict:
    import numpy as np

    start, end = chunk.start_ms, chunk.start_ms + chunk.duration_ms
    selection = [word for word in words if start <= word["start_ms"] < word["end_ms"] <= end]
    native = [
        token
        for word in selection
        for token in tokens(word["text"], (word["start_ms"], word["end_ms"]))
    ]
    captions = [
        Word(word, (cue["start_ms"], cue["end_ms"]))
        for cue in cues
        if cue["start_ms"] < end and cue["end_ms"] > start
        for word in normalized_words(cue["publisher_text"])
    ]
    if not native or not captions or chunk.duration_ms != CLIP_MS:
        raise ValueError("a fixed clip is missing speech, complete audio, or captions")
    pcm = np.frombuffer(chunk.pcm, dtype="<i2").astype(np.float32) / 32768
    began = perf_counter()
    (result,) = aligner.align(
        audio=(pcm, SAMPLE_RATE),
        text=" ".join(word["text"] for word in selection),
        language="English",
    )
    elapsed = perf_counter() - began
    aligned = []
    previous_end = 0.0
    zero = 0
    for item in result.items:
        left, right = item.start_time, item.end_time
        if not previous_end <= left <= right <= CLIP_MS / 1000:
            raise ValueError("Qwen3 returned an invalid timeline")
        previous_end = right
        zero += left == right
        aligned.extend(tokens(item.text, (start + round(left * 1000), start + round(right * 1000))))
    return {
        "start_ms": start,
        "duration_ms": chunk.duration_ms,
        "pcm_sha256": sha256(chunk.pcm).hexdigest(),
        "alignment_wall_seconds": elapsed,
        "hypothesis_words": len(native),
        "complete_cue_words": sum(
            start <= word.interval[0] < word.interval[1] <= end for word in captions
        ),
        "exact_aligner_text": [word.text for word in native] == [word.text for word in aligned],
        "zero_width_aligner_intervals": zero,
        **cue_agreement(captions, native, aligned, (start, end)),
    }


def run(source: Path, observation: Path, model: Path) -> dict:
    upload, review = source / "lecture-first-two-hours.ogg", source / "review.json"
    if (
        not all(path.resolve(strict=True).is_relative_to(source) for path in (upload, review))
        or digest(upload) != UPLOAD
        or digest(review) != REVIEW
        or digest(observation) != OBSERVATION
    ):
        raise ValueError("the upload, review and recognition result must match their pins")
    windows = json.loads(review.read_bytes())["windows"]
    recognition = json.loads(observation.read_bytes())
    decoder = subprocess.check_output(["ffmpeg", "-version"], encoding="utf-8").splitlines()[0]
    vad = version("webrtcvad-wheels")
    if not decoder.startswith(DECODER_PREFIX) or vad != "2.0.14.post1":
        raise ValueError("the decoder environment differs from the native result")
    aligner, pins, setup_seconds = load_aligner(model)
    selected = {base + offset: name for name, base in WINDOWS.items() for offset in OFFSETS_MS}
    results = {name: [] for name in WINDOWS}
    decoded_ms = 0
    with upload.open("rb") as file:
        for chunk in audio_chunks(file, vad=False):
            if chunk.start_ms != decoded_ms:
                raise ValueError("the decoded clip timeline is not contiguous")
            decoded_ms += chunk.duration_ms
            name = selected.get(chunk.start_ms)
            if name is not None:
                results[name].append(
                    measure(chunk, windows[name]["caption_cues"], recognition["words"], aligner)
                )
                print(f"Aligned fixed NIST clip at {chunk.start_ms // 1000}s.", flush=True)
    if decoded_ms != 7_200_000 or any(len(rows) != len(OFFSETS_MS) for rows in results.values()):
        raise ValueError("the complete pinned sample was not measured")
    return {
        "scope": "local development, publisher cue agreement",
        "audio_upload_sha256": UPLOAD,
        "caption_review_sha256": REVIEW,
        "parakeet_observation_sha256": OBSERVATION,
        "aligner_manifest_sha256": digest(PINS),
        "aligner_repository": pins["repository"],
        "aligner_revision": pins["revision"],
        "packages": {**PACKAGES, "webrtcvad-wheels": vad, "numpy": version("numpy")},
        "decoder": decoder,
        "device": "cpu",
        "concurrency": 1,
        "torch_threads": THREADS,
        "dtype": "float32",
        "initialization_seconds": setup_seconds,
        "source_decoded_ms": decoded_ms,
        "cue_allowance_ms": TOLERANCE_MS,
        "publisher_cues_human_verified": False,
        "independent_word_timing_labels": 0,
        "hosted_requests": 0,
        "release_eligible": False,
        "clips": results,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("source", "observation", "model-dir", "output"):
        parser.add_argument(f"--{name}", required=True, type=Path)
    args = parser.parse_args()
    root = Path("eval/data").resolve()
    source, observation, output = (
        path.resolve() for path in (args.source, args.observation, args.output)
    )
    if output.exists() or any(
        not path.is_relative_to(root) for path in (source, observation, output)
    ):
        parser.error("use pinned inputs and a fresh output under ignored eval/data")
    try:
        result = run(source, observation, args.model_dir.resolve(strict=True))
        with output.open("x", encoding="utf-8", newline="\n") as file:
            json.dump(result, file, indent=2, allow_nan=False)
            file.write("\n")
    except (AudioError, OSError, RuntimeError, ValueError, subprocess.SubprocessError):
        parser.exit(1, "The pinned NIST alignment trial could not complete.\n")


if __name__ == "__main__":
    main()
