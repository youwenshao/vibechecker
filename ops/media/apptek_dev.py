"""Prepare five developer clips from AppTek's licensed diarization release."""

import json
import subprocess
from hashlib import sha256
from pathlib import Path, PurePosixPath
from tempfile import TemporaryDirectory
from urllib.parse import quote

import httpx

SOURCE = "apptek-com/apptek_callcenter_dialogues"
REVISION = "82a72903da3c868604f6dc20ddc8788b25ed4f86"
HUB = f"https://huggingface.co/datasets/{SOURCE}/resolve/{REVISION}/diarization/"
ACCENTS = {
    "en-CN": "chinese",
    "en-IN": "indian",
    "en-GB_SCT": "scottish",
    "en-US_Southern": "southern-us",
    "en-US_General": "general-american",
}


def clip(client, prefix: str, accent: str, output: Path, scratch: Path):
    metadata = client.get(f"{HUB}{prefix}/metadata.jsonl").raise_for_status()
    session = json.loads(metadata.text.splitlines()[0])
    relative = PurePosixPath(session["file_name"])
    if relative.parts[0] != "audio" or ".." in relative.parts or relative.suffix != ".wav":
        raise ValueError("unexpected AppTek asset path")
    original = scratch / f"{accent}.wav"
    with (
        client.stream("GET", f"{HUB}{prefix}/{quote(str(relative))}") as response,
        original.open("xb") as audio_file,
    ):
        response.raise_for_status()
        for block in response.iter_bytes():
            audio_file.write(block)
    segments = sorted(session["segments"], key=lambda entry: entry["start"])
    # End the clip at the beginning of the first segment extending beyond 60 s.
    # Remove any segments crossing that boundary from the reference.
    boundary = min(60, min((row["start"] for row in segments if row["end"] > 60), default=60))
    while crossing := [row for row in segments if row["start"] < boundary < row["end"]]:
        boundary = min(row["start"] for row in crossing)
    selected = [row for row in segments if row["end"] <= boundary]
    path = output / f"apptek-{accent}.wav"
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-n",
            "-i",
            str(original),
            "-t",
            str(boundary),
            "-ac",
            "1",
            "-ar",
            "16000",
            str(path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    return {
        "id": path.stem,
        "source": "apptek",
        "audio": path.name,
        "audio_sha256": sha256(path.read_bytes()).hexdigest(),
        "speakers": sorted({row["speaker_id"].lower().replace("_", "-") for row in segments}),
        "session": path.stem,
        "accent": accent,
        "seconds": boundary,
        "reference": " ".join(row["text"] for row in selected),
        "development_only": True,
    }


def main():
    output = Path("eval/data/asr-apptek-five")
    output.mkdir(parents=True, exist_ok=False)
    with (
        TemporaryDirectory(dir=output) as temp,
        httpx.Client(timeout=90, follow_redirects=True) as client,
    ):
        rows = [
            clip(client, prefix, accent, output, Path(temp)) for prefix, accent in ACCENTS.items()
        ]
    (output / "inventory.json").write_text(json.dumps(rows, indent=2), encoding="utf8")
    print(
        f"Prepared {len(rows)} development recordings, {sum(row['seconds'] for row in rows):.1f}s"
    )


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        httpx.HTTPError,
        ValueError,
        KeyError,
        IndexError,
        subprocess.CalledProcessError,
    ):
        raise SystemExit(
            "AppTek intake could not prepare the pinned development samples."
        ) from None
