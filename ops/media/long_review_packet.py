"""Render a local listening packet and verify independent long-recording labels."""

import hashlib
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from vibechecker_media.text import normalized_words

WINDOW_MS = 900_000
PROMPT_BAND_MS = 45_000


def bind_packet(data: dict) -> dict:
    payload = json.dumps(data, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {**data, "packet_sha256": hashlib.sha256(payload).hexdigest()}


def write_packet(prepared: list[tuple[Path, dict]], data: dict, output: Path) -> dict:
    html = Path(__file__).with_suffix(".html").read_text(encoding="utf-8")
    embedded = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c")
    if output.exists():
        raise FileExistsError("use a fresh packet directory")
    with TemporaryDirectory(dir=output.parent) as temp:
        packet = Path(temp) / "packet"
        packet.mkdir()
        for wav, window in prepared:
            shutil.copyfile(wav, packet / window["wav"])
        (packet / "listen.html").write_text(
            html.replace("__PACKET_DATA__", embedded), encoding="utf-8"
        )
        packet.rename(output)
    return {
        "packet_sha256": data["packet_sha256"],
        "source_manifest_sha256": data["source_manifest_sha256"],
        "windows": len(prepared),
        "anchor_prompts": sum(len(window["prompts"]) for _, window in prepared),
        "human_labels": 0,
    }


def read_review(data: dict, review_file: Path) -> tuple[str, dict[str, str], list[dict]]:
    review = json.loads(review_file.read_bytes())
    reviewer = review["reviewer"].strip()
    if review["packet_sha256"] != data["packet_sha256"] or not reviewer:
        raise ValueError("reviewer ID and the matching packet are required")

    references, anchors = {}, []
    for window, row in zip(data["windows"], review["windows"], strict=True):
        reference = row["reference"].strip()
        words = set(normalized_words(reference))
        if (
            row["id"] != window["id"]
            or row["audio_sha256"] != window["sha256"]
            or row["source_start_ms"] != window["source_start_ms"]
            or row["verified"] is not True
            or not words
        ):
            raise ValueError("the audio and its verified reference must match the review packet")
        references[window["id"]] = reference
        offset = window["source_start_ms"]
        labeled = len(anchors)
        for prompt, label in zip(window["prompts"], row["anchors"], strict=True):
            if label["id"] != prompt["id"] or label["word"] != prompt["word"]:
                raise ValueError("annotation does not match the anchor prompt")
            start, end = label["start_ms"], label["end_ms"]
            if label["missing"] is True and start is None and end is None:
                continue
            earliest, latest = 0, WINDOW_MS
            if data.get("use_search_bands"):
                earliest, latest = prompt["cue_start_ms"], prompt["cue_end_ms"]
            if (
                label["missing"] is not False
                or type(start) is not int
                or type(end) is not int
                or not earliest <= start < end <= latest
                or prompt["word"] not in words
            ):
                raise ValueError("record a valid word interval or mark the word missing")
            anchors.append(
                {"text": prompt["word"], "start_ms": offset + start, "end_ms": offset + end}
            )
        if data.get("use_search_bands") and len(anchors) == labeled:
            raise ValueError("each window requires a timed word")
    if not anchors:
        raise ValueError("no timed words were labeled")
    return reviewer, references, sorted(anchors, key=lambda anchor: anchor["start_ms"])
