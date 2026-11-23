"""Render paired synthetic technical speech and glossary distractors."""

import argparse
import json
import subprocess
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from vibechecker_eval.asr_data import Recording
from vibechecker_eval.asr_metrics import occurrences
from vibechecker_eval.registry import sha256
from vibechecker_media.text import normalized_words

VOICES = ("en-us", "en-gb")
CASES = (
    (
        "database",
        (
            "write ahead log",
            "serializable isolation",
            "multi version concurrency control",
            "B tree",
            "deadlock",
        ),
        (
            "The write ahead log supports recovery. We compare serializable isolation, multi version "
            "concurrency control, a B tree index, and deadlock detection."
        ),
        (
            "After a crash, the database replays recent changes. Two updates can block each other when "
            "both sessions try to modify the same record."
        ),
    ),
    (
        "optics",
        (
            "diffraction grating",
            "Fraunhofer diffraction",
            "Fabry Perot",
            "interferometry",
            "birefringence",
        ),
        (
            "A diffraction grating produces Fraunhofer diffraction. The Fabry Perot cavity illustrates "
            "interferometry, and the crystal shows birefringence."
        ),
        (
            "A beam spreads after it passes through the narrow opening. Rotating the crystal changes "
            "the direction of the light emerging through the lens."
        ),
    ),
    (
        "geophysics",
        (
            "Wadati Benioff zone",
            "Mohorovicic discontinuity",
            "isostatic rebound",
            "subduction",
            "bathymetry",
        ),
        (
            "The Wadati Benioff zone traces subduction. The Mohorovicic discontinuity, isostatic rebound, "
            "and bathymetry give us other ways to interpret the region."
        ),
        (
            "The team maps seafloor depth and compares it with earthquake locations. The ground rises "
            "slowly in places where a thick ice sheet has melted."
        ),
    ),
    (
        "econometrics",
        (
            "heteroskedasticity",
            "instrumental variable",
            "Hausman test",
            "endogeneity",
            "difference in differences",
        ),
        (
            "The Hausman test checks endogeneity. An instrumental variable can help, and we also discuss "
            "heteroskedasticity and difference in differences."
        ),
        (
            "The appendix compares our estimated effects across groups after adjusting for baseline "
            "outcomes. The confidence intervals for the smallest group are wide."
        ),
    ),
    (
        "linear-algebra",
        (
            "Cholesky factorization",
            "Gershgorin discs",
            "Schur complement",
            "eigenspace",
            "Krylov subspace",
        ),
        (
            "We start with Cholesky factorization and Gershgorin discs. Then we use a Schur complement, "
            "an eigenspace, and a Krylov subspace."
        ),
        (
            "A matrix gives us a compact representation of the system. We choose the next direction "
            "by multiplying the current vector and comparing the residual."
        ),
    ),
    (
        "thermodynamics",
        ("Clausius Clapeyron", "enthalpy", "Gibbs free energy", "fugacity", "Maxwell construction"),
        (
            "The Clausius Clapeyron relation links pressure and enthalpy. We also use Gibbs free energy, "
            "fugacity, and the Maxwell construction."
        ),
        (
            "The pressure changes when we heat the sample. At equilibrium the liquid and the vapor "
            "can coexist while the temperature stays constant."
        ),
    ),
)


def render(text: str, voice: str, path: Path) -> float:
    speech = subprocess.run(
        ["espeak-ng", "--stdin", "--stdout", "-v", voice, "-s", "155"],
        input=text.encode(),
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            "pipe:0",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-c:a",
            "pcm_s16le",
            "-fflags",
            "+bitexact",
            str(path),
        ],
        input=speech.stdout,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=True,
    )
    with wave.open(str(path)) as audio:
        return audio.getnframes() / audio.getframerate()


def prepare(output: Path) -> list[Recording]:
    if not output.resolve().is_relative_to(Path("eval/data").resolve()) or output.exists():
        raise ValueError("use a new directory below ignored eval/data")
    output.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    with TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch) / "stage"
        stage.mkdir()
        for topic, terms, positive, foil in CASES:
            for term in terms:
                if (
                    occurrences(normalized_words(positive), normalized_words(term)) != 1
                    or occurrences(normalized_words(foil), normalized_words(term)) != 0
                ):
                    raise ValueError("expected each glossary term once in its positive script")
            for voice in VOICES:
                for arm, script in (("positive", positive), ("foil", foil)):
                    recording_id = f"{topic}-{voice}-{arm}"
                    path = stage / f"{recording_id}.wav"
                    seconds = render(script, voice, path)
                    rows.append(
                        Recording(
                            id=recording_id,
                            source="synthetic-glossary",
                            audio=path.name,
                            audio_sha256=sha256(path),
                            speakers=(f"espeak-{voice}",),
                            session=f"{topic}-{voice}",
                            seconds=seconds,
                            reference=script,
                            terms=terms,
                            development_only=True,
                        )
                    )
        (stage / "inventory.json").write_text(
            json.dumps([row.model_dump(mode="json") for row in rows], indent=2) + "\n",
            encoding="utf8",
            newline="\n",
        )
        stage.rename(output)
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        rows = prepare(args.output)
        words = sum(len(normalized_words(row.reference)) for row in rows)
        print(f"Prepared {len(rows)} synthetic clips and {words} reference words.")
    except (OSError, ValueError, wave.Error, subprocess.SubprocessError):
        parser.exit(2, "Could not prepare the local glossary development sample.\n")


if __name__ == "__main__":
    main()
