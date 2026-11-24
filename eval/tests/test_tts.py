import csv
import io
import json
import shutil
import wave
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from vibechecker_eval import tts_holdout, tts_roundtrip
from vibechecker_eval.tts_anchors import ANCHOR_HASH, score_anchors
from vibechecker_eval.tts_dev import BANK_HASH, EvaluationError, Sample, digest, read_bank
from vibechecker_eval.tts_listening import score_ratings
from vibechecker_eval.tts_metrics import prepare_listening, term_counts, timing_counts
from vibechecker_media import asr_runtime
from vibechecker_media.asr import Recognition
from vibechecker_media.narration import TimedSpeech
from vibechecker_media.study_video import Caption

BANK = Path(__file__).resolve().parents[1] / "tts/scripts.json"


def test_spelling_alternatives_preserve_expected_occurrences():
    script = {
        "text": "The result is six volts. Six volts is the answer.",
        "terms": [["six volts", "6 volts"], ["answer"]],
    }
    assert term_counts(script, "Six volts, followed by 6 volts; that is the answer.") == (3, 3)
    assert term_counts(script, "6 volts, that is the answer.", numeric=True) == (1, 2)


def test_turbo_frames_stitch_relative_timing_and_detect_out_of_bounds():
    frames = [
        {"chars": ["a", " "], "char_start_times_ms": [0, 50], "char_durations_ms": [50, 50]},
        {"chars": ["b"], "char_start_times_ms": [0], "char_durations_ms": [60]},
    ]
    result = timing_counts("eleven_v4_turbo", "a b", frames, 0.16)
    assert result["timed_units"] == result["reference_units"] == 2
    assert result["caption_usable"] is True
    assert timing_counts("eleven_v4_turbo", "a b", frames, 0.04)["caption_usable"] is False


def test_kokoro_timeline_can_end_with_a_zero_duration_punctuation_marker():
    timeline = [
        {"phoneme": "ɑ", "start": 0.0, "end": 0.9},
        {"phoneme": ".", "start": 0.9, "end": 0.9},
    ]
    result = timing_counts("kokoro-onnx-int8", "a.", timeline, 1.0)
    assert result["valid_timeline"] is True and result["timed_units"] == 1
    timeline[1]["phoneme"] = "ɑ"
    assert timing_counts("kokoro-onnx-int8", "a.", timeline, 1.0)["valid_timeline"] is False


def test_listening_deck_balances_combinations_and_keeps_model_labels_private(tmp_path):
    models = ["eleven_v4", "eleven_flash_v2_5", "kokoro-onnx-int8"]
    samples = tmp_path / "audio"
    scripts = read_bank(BANK)
    for name in models:
        store = samples / name / "playback"
        store.mkdir(parents=True)
        for row in scripts:
            (store / (row["id"] + ".wav")).write_bytes(b"fixture")
    target = tmp_path / "deck"
    prepare_listening(BANK, samples, models, target)
    key = json.loads((target / "private-map.json").read_text(encoding="utf-8"))
    counts = Counter(
        (row["script"], *sorted([row["a"], row["b"]])) for row in key["tasks"].values()
    )
    assert len(counts) == 36 and set(counts.values()) == {1}
    placements = Counter((row["a"], row["b"]) for row in key["tasks"].values())
    assert len(placements) == 6 and set(placements.values()) == {6}
    assert len(list((target / "listener").glob("*.wav"))) == 72
    for form in (target / "listener").glob("*.html"):
        page = form.read_text(encoding="utf-8")
        assert all(name not in page for name in models)
        assert all(row["id"] not in page for row in scripts)


def test_ratings_score_ties_reverse_positions_and_reject_duplicate_rows(tmp_path):
    mapping = tmp_path / "key.json"
    mapping.write_text(
        json.dumps(
            {
                "script_bank": BANK_HASH,
                "split": "development",
                "tasks": {
                    "01": {"a": "model-a", "b": "model-b", "script": "one"},
                    "02": {"a": "model-b", "b": "model-a", "script": "two"},
                },
            }
        ),
        encoding="utf-8",
    )
    data = tmp_path / "ratings.csv"
    csv = "listener,task,preference,clarity_a,clarity_b\nid-1,01,tie,3,3\nid-2,02,B,2,5\n"
    data.write_text(csv, encoding="utf-8")
    report = score_ratings(mapping, [data])
    [result] = report["comparisons"]
    assert (result["wins"], result["ties"], result["losses"]) == (1, 1, 0)
    assert result["tie_weighted_preference"] == 0.75
    assert result["mean_clarity_first"] == 4 and result["mean_clarity_second"] == 2.5
    assert result["interval95_listener_script"] is not None
    assert "id-1" not in str(report)
    data.write_text(csv + "id-1,01,A,5,1\n", encoding="utf-8")
    with pytest.raises(EvaluationError, match="duplicate"):
        score_ratings(mapping, [data])


def test_held_out_ratings_are_bound_to_the_participant_and_assigned_form(tmp_path):
    mapping = tmp_path / "key.json"
    mapping.write_text(
        json.dumps(
            {
                "script_bank": BANK_HASH,
                "split": "held_out",
                "shortlist_sha256": "1" * 64,
                "comparison_sha256": "2" * 64,
                "tasks": {
                    "01": {"a": "model-a", "b": "model-b", "script": "one", "form": 1},
                    "02": {"a": "model-b", "b": "model-a", "script": "two", "form": 2},
                },
            }
        ),
        encoding="utf-8",
    )
    roster = tmp_path / "roster.json"
    roster.write_text(
        json.dumps(
            {
                "listening_map_sha256": digest(mapping),
                "participants": {
                    "code-1": {"form": 1, "ratings": "rating.csv"},
                    "code-2": {"form": 2, "ratings": None},
                },
            }
        ),
        encoding="utf-8",
    )
    ratings = tmp_path / "rating.csv"
    header = "listener,task,preference,clarity_a,clarity_b\n"
    ratings.write_text(header + "code-1,01,A,4,4\n", encoding="utf-8")
    [pair] = score_ratings(mapping, [], roster=roster)["comparisons"]
    assert pair["ratings"] == pair["rated_tasks"] == 1

    for line in ("code-1,02,A,4,4\n", "code-2,01,A,4,4\n"):
        ratings.write_text(header + line, encoding="utf-8")
        with pytest.raises(EvaluationError, match="invalid or duplicate rating"):
            score_ratings(mapping, [], roster=roster)


def test_held_out_timings_count_absent_and_invalid_anchors_separately(tmp_path):
    anchors = BANK.with_name("held-out-anchors.json")
    clip = "1" * 24
    manifest = tmp_path / "clip-map.json"
    manifest.write_text(
        json.dumps(
            {
                "anchors_sha256": ANCHOR_HASH,
                "split": "held_out",
                "clips": {
                    clip: {"candidate": "fixture", "script": "eigensystem", "duration_ms": 1000}
                },
            }
        ),
        encoding="utf-8",
    )
    human = tmp_path / "human.csv"
    estimates = tmp_path / "estimates.csv"
    header = "clip,anchor,start_ms,end_ms\n"
    human.write_text(
        header + f"{clip},eigenvector,100,300\n{clip},matrix,400,600\n"
        f"{clip},eigenvalue,650,800\n{clip},negative,,\n",
        encoding="utf-8",
    )
    estimates.write_text(
        header + f"{clip},eigenvector,80,350\n{clip},matrix,330,400\n"
        f"{clip},eigenvalue,690,830\n{clip},negative,1000,1100\n",
        encoding="utf-8",
    )
    report = score_anchors(BANK, anchors, manifest, human, estimates)
    result = report["candidates"]["fixture"]
    assert report["expected_anchors_per_candidate"] == 48
    assert result["human_labeled"] == 3 and result["human_marked_absent"] == 1
    assert (
        result["paired"] == 2
        and result["estimated_nonmonotonic"] == result["estimated_invalid"] == 1
    )
    assert result["start_error"] == {"median_absolute_ms": 30, "p95_absolute_ms": 40}
    assert result["end_error"] == {"median_absolute_ms": 40, "p95_absolute_ms": 50}
    assert clip not in str(report)


def test_held_out_bundle_binds_blind_ratings_and_timing_to_verified_audio(
    tmp_path, monkeypatch, asr_release_report
):
    anchors = BANK.with_name("held-out-anchors.json")
    root = tmp_path / "held-out"
    candidates = ["eleven_v4", "kokoro-onnx-int8"]
    shortlist = tts_holdout.freeze(BANK, anchors, root, candidates)
    with pytest.raises(FileExistsError):
        tts_holdout.freeze(BANK, anchors, root, candidates)

    def fixture_audio(value: int) -> bytes:
        output = io.BytesIO()
        with wave.open(output, "wb") as wav:
            wav.setparams((1, 2, 24000, 0, "NONE", "not compressed"))
            wav.writeframes(bytes((value, 0)) * 24000)
        return output.getvalue()

    class KokoroFixture:
        def __init__(self, _assets):
            pass

        def synthesize(self, text, *, locale, spans):
            assert locale == "en"
            offsets = tuple(
                (round(start * 1000 / len(text)), round(end * 1000 / len(text)))
                for start, end in spans
            )
            return TimedSpeech(fixture_audio(2), (Caption(0, 1000, text),), None, "wav", offsets)

    def eleven_fixture(_client, _key, _model):
        def generate(text):
            seconds = [offset / len(text) for offset in range(len(text) + 1)]
            timing = {
                "characters": list(text),
                "character_start_times_seconds": seconds[:-1],
                "character_end_times_seconds": seconds[1:],
            }
            return Sample(fixture_audio(1), "wav", timing, credits=1, revision="fixture")

        return generate

    preflights = []
    monkeypatch.setattr(tts_holdout, "KokoroNarration", KokoroFixture)
    monkeypatch.setattr(tts_holdout, "_hosted", eleven_fixture)
    monkeypatch.setattr(tts_holdout, "local_key", lambda: "fixture")
    monkeypatch.setattr(
        tts_holdout, "included_balance", lambda _client, _key, budget: preflights.append(budget)
    )

    def normalize(source, destination):
        shutil.copyfile(source, destination)
        return 1.0

    monkeypatch.setattr(tts_holdout, "_normalized_audio", normalize)
    scripts = read_bank(BANK, "held_out")
    for candidate in candidates:
        options = SimpleNamespace(
            candidate=candidate,
            kokoro_assets=root,
            magpie_executable=None,
            magpie_model_dir=None,
        )
        tts_holdout.synthesize(BANK, anchors, root, options)
        tts_holdout.synthesize(BANK, anchors, root, options)
        directory = root / "measurements" / candidate
        assert len(list(directory.glob("*.wav"))) == len(scripts)
        assert json.loads((directory / "configuration.json").read_bytes())["split"] == "held_out"

    assert preflights == [sum(len(row["text"]) for row in scripts)]
    raw = root / "measurements" / "eleven_v4" / (scripts[0]["id"] + ".wav")
    raw.write_bytes(b"different audio")
    with pytest.raises(EvaluationError, match="audio checksum mismatch"):
        tts_holdout.prepare(BANK, anchors, root)
    assert not (root / "review").exists()
    raw.write_bytes(fixture_audio(1))
    tts_holdout.prepare(BANK, anchors, root)
    review = root / "review"
    listening = review / "listening" / "private-map.json"
    caption_map = review / "captions" / "clip-map.json"
    observations = json.loads((review / "observations.json").read_bytes())
    key = json.loads(listening.read_bytes())
    clips = json.loads(caption_map.read_bytes())
    for manifest in (key, clips, observations):
        assert manifest["shortlist_sha256"] == shortlist
        assert manifest["comparison_sha256"] == observations["comparison_sha256"]

    listener = review / "listening" / "listener"
    listener_form = listener / "form-1.html"
    form_payload = (
        listener_form.read_text(encoding="utf-8")
        .split('<script id="data" type="application/json">', 1)[1]
        .split("</script>", 1)[0]
    )
    rows = json.loads(form_payload)
    track = listener / rows[0]["a"]
    original_track = track.read_bytes()
    track.write_bytes(b"changed listening copy")
    with pytest.raises(EvaluationError, match="listening audio differs"):
        tts_holdout.prepare_listening_packets(BANK, root)
    assert not (root / "listener-packets").exists()
    track.write_bytes(original_track)
    with listener_form.open("a", encoding="utf-8") as page:
        page.write("<!-- only in the source form -->")
    assert tts_holdout.prepare_listening_packets(BANK, root) == 1
    with ZipFile(root / "listener-packets" / "form-1.zip") as packet:
        assert set(packet.namelist()) == {
            "form-1.html",
            *(row[arm] for row in rows for arm in "ab"),
        }
        assert packet.read(track.name) == original_track and packet.testzip() is None
        assert b"only in the source form" not in packet.read("form-1.html")

    annotator = review / "captions" / "annotator"
    for clip, row in clips["clips"].items():
        assert digest(annotator / (clip + ".wav")) == row["audio_sha256"]
    prompts = (annotator / "prompts.json").read_text(encoding="utf8")
    assert all(candidate not in prompts for candidate in candidates)
    expected_prompts = json.loads(prompts)

    form = annotator / "review.html"
    original = form.read_text(encoding="utf8")
    embedded = original.partition('<script id="data" type="application/json">')[2]
    data = embedded.partition("</script>")[0]
    assert json.loads(data) == [
        {"clip": clip, "anchors": expected_prompts[clip], "duration_ms": 1000}
        for clip in sorted(clips["clips"])
    ]
    form.unlink()
    first_wav = annotator / (next(iter(clips["clips"])) + ".wav")
    verified_audio = first_wav.read_bytes()
    first_wav.write_bytes(b"changed reviewer copy")
    with pytest.raises(EvaluationError, match="annotator files differ"):
        tts_holdout.prepare_caption_form(BANK, anchors, root)
    assert not form.exists()
    first_wav.write_bytes(verified_audio)
    assert tts_holdout.prepare_caption_form(BANK, anchors, root) == len(clips["clips"])
    assert form.read_text(encoding="utf8") == original

    ratings = tmp_path / "ratings.csv"
    with ratings.open("w", encoding="utf8", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["listener", "task", "preference", "clarity_a", "clarity_b"])
        for index, task in enumerate(key["tasks"]):
            writer.writerow([f"test-{index % 2}", task, "tie", 4, 4])
    preference = score_ratings(listening, [ratings])
    [pair] = preference["comparisons"]
    assert pair["planned_tasks"] == pair["rated_tasks"] == len(scripts)
    assert pair["tie_weighted_preference"] == 0.5
    assert preference["comparison_sha256"] == observations["comparison_sha256"]
    assert (
        preference["listening_map_sha256"] == observations["review_inputs"]["listening_map_sha256"]
    )

    estimates = review / "captions" / "estimates.csv"
    timing = score_anchors(BANK, anchors, caption_map, estimates, estimates)
    assert timing["comparison_sha256"] == observations["comparison_sha256"]
    for name in ("caption_map_sha256", "caption_estimates_sha256"):
        assert timing[name] == observations["review_inputs"][name]
    assert all(row["paired"] == 48 for row in timing["candidates"].values())

    release = asr_release_report(version="asr-fixture")
    snapshot = release["serving_configurations"][release["primary"]]
    runtime = root / "runtime.json"
    runtime.write_bytes(snapshot.encode())
    monkeypatch.setattr(asr_runtime, "capture", lambda *_: json.loads(snapshot))
    speech_report = root / "eligible-asr.json"
    speech_report.write_text(json.dumps(release), encoding="utf8")
    args = SimpleNamespace(
        workspace=root,
        bank=BANK,
        development=False,
        runtime_config=runtime,
        asr_report=speech_report,
        model_dir=None,
        allow_hosted=False,
    )
    with pytest.raises(EvaluationError, match="approved hosted processor"):
        tts_roundtrip.run(args)
    assert not (root / "round-trip.json").exists()
    args.allow_hosted = True
    opened = []
    monkeypatch.setattr(
        tts_roundtrip,
        "open_recognizer",
        lambda configuration, *_: opened.append(configuration.candidate),
    )
    transcript = {script["id"]: script["text"] for script in scripts}
    monkeypatch.setattr(
        tts_roundtrip,
        "recognize_recording",
        lambda _provider, path: Recognition(transcript[path.stem]),
    )
    track = review / "playback" / "eleven_v4" / raw.name
    track.write_bytes(b"unexpected playback")
    with pytest.raises(EvaluationError, match="playback differs"):
        tts_roundtrip.run(args)
    assert not opened
    track.write_bytes(fixture_audio(1))

    round_trip = tts_roundtrip.run(args)
    assert round_trip["split"] == "held_out" and round_trip["status"] == "complete"
    assert round_trip["asr_release_sha256"] == digest(speech_report)
    assert round_trip["asr_round_trip_artifact"] == digest(runtime)
    assert round_trip["comparison_sha256"] == observations["comparison_sha256"]
    assert all(result["terms_recall"] == 1 for result in round_trip["candidates"].values())
    assert all(text not in str(round_trip) for text in transcript.values())
    assert opened == ["scribe-v3"]
    with pytest.raises(FileExistsError):
        tts_roundtrip.run(args)
    assert opened == ["scribe-v3"]
