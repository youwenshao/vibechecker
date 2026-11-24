"""Generate the RFC-007 synthetic non-speech development inventory."""

import argparse
import json
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
from scipy.signal import butter, sosfilt
from vibechecker_eval.asr_data import Recording
from vibechecker_eval.registry import sha256

SEED = 20261124
RATE = 16_000
SECONDS = 30
CONDITIONS = ("hiss", "hum-50hz", "hum-60hz", "ventilation")


def _unit_rms(signal: np.ndarray) -> np.ndarray:
    return signal / np.sqrt(np.mean(np.square(signal)))


def _signal(condition: str, rng: np.random.Generator, time: np.ndarray) -> np.ndarray:
    white = rng.standard_normal(len(time))
    if condition == "hiss":
        shaped = sosfilt(butter(2, (80, 3000), "bandpass", fs=RATE, output="sos"), white)
        target_db = -46
    elif condition == "ventilation":
        low = sosfilt(butter(2, (45, 450), "bandpass", fs=RATE, output="sos"), white)
        envelope = 0.65 + 0.35 * np.sin(2 * np.pi * 0.25 * time + rng.uniform(0, 2 * np.pi))
        shaped = low * envelope
        target_db = -40
    else:
        base = 50 if condition == "hum-50hz" else 60
        hum = sum(
            np.sin(2 * np.pi * base * harmonic * time + rng.uniform(0, 2 * np.pi)) / harmonic
            for harmonic in (1, 2, 3)
        )
        low = sosfilt(butter(2, 700, fs=RATE, output="sos"), white)
        shaped = _unit_rms(hum) + 0.15 * _unit_rms(low)
        target_db = -42
    pcm = np.rint(32767 * 10 ** (target_db / 20) * _unit_rms(shaped))
    if not np.all(np.isfinite(pcm)) or np.max(np.abs(pcm)) >= 32767 or not np.any(pcm):
        raise ValueError("invalid diagnostic waveform")
    return pcm.astype("<i2")


def prepare(output: Path) -> None:
    if not output.resolve().is_relative_to(Path("eval/data").resolve()) or output.exists():
        raise ValueError("use a new directory under ignored eval/data")
    output.parent.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEED)
    time = np.arange(RATE * SECONDS) / RATE
    with TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch) / "stage"
        stage.mkdir()
        rows = []
        for condition in CONDITIONS:
            for index in range(10):
                clip = f"{condition}-{index:02d}"
                audio = stage / f"{clip}.wav"
                with wave.open(str(audio), "wb") as stream:
                    stream.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
                    stream.writeframes(_signal(condition, rng, time).tobytes())
                row = Recording(
                    id=clip,
                    source="synthetic-nonspeech",
                    audio=audio.name,
                    audio_sha256=sha256(audio),
                    speakers=("generated-nonspeech",),
                    session=condition,
                    kind="silence",
                    seconds=SECONDS,
                    reference="",
                    development_only=True,
                )
                rows.append(row.model_dump(mode="json"))
        (stage / "inventory.json").write_text(
            json.dumps(rows, indent=2, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        stage.rename(output)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        prepare(args.output)
    except (OSError, ValueError):
        parser.exit(1, "Could not prepare the local non-speech diagnostic.\n")


if __name__ == "__main__":
    main()
