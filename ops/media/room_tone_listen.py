"""Create a local listening page from a staged room-tone review manifest."""

import argparse
import json
from pathlib import Path
from urllib.parse import quote

from vibechecker_eval.registry import sha256

from .asr_whisper_parity import private


def prepare(sheet: Path, output: Path | None = None) -> Path:
    sheet = private(sheet)
    output = private(output) if output is not None else sheet.with_name("listen.html")
    if output.parent != sheet.parent:
        raise ValueError("keep the listening page beside the review manifest")
    review = json.loads(sheet.read_bytes())
    rows = review["recordings"]
    if not rows:
        raise ValueError("no recordings in the review")
    urls = []
    for row in rows:
        audio = (sheet.parent / row["audio"]).resolve(strict=True)
        relative = audio.relative_to(sheet.parent).as_posix()
        if sha256(audio) != row["audio_sha256"]:
            raise ValueError("review audio checksum mismatch")
        urls.append(quote(relative))
    payload = json.dumps({"review": review, "urls": urls}).replace("<", r"\u003c")
    template = Path(__file__).with_suffix(".html").read_text(encoding="utf8")
    with output.open("x", encoding="utf8", newline="\n") as stream:
        stream.write(template.replace("__ROOM_TONE_REVIEW__", payload))
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sheet", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        print(prepare(args.sheet, args.output))
    except (OSError, ValueError, KeyError, TypeError):
        parser.exit(1, "Could not verify the review manifest and its local audio.\n")


if __name__ == "__main__":
    main()
