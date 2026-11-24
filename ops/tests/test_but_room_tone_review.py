import json
from hashlib import sha256

import pytest
from vibechecker_eval.asr_data import assign_splits, groups_for

from ops.media import but_room_tone_review as room_tone
from ops.media import demand_room_tone_review as demand


def test_room_tone_inventory_binds_approval_to_source_audio_and_group(tmp_path, monkeypatch):
    source = tmp_path / "audio"
    source.mkdir()
    rows = []
    for group in ("session-a", "session-b", "session-c"):
        raw = group.encode()
        relative = f"audio/{group}.wav"
        (tmp_path / relative).write_bytes(raw)
        rows.append(
            {
                "audio": relative,
                "audio_sha256": sha256(raw).hexdigest(),
                "samples": 960_035,
                "source_session": group,
                "room_tone_confirmed": None,
                "contains_speech_or_music": None,
                "reviewer": None,
            }
        )
    document = {"recordings": rows}
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    monkeypatch.setattr(room_tone, "REVIEW_CONTENT_SHA256", sha256(canonical).hexdigest())
    sheet = tmp_path / "review.json"
    sheet.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="no clips"):
        room_tone.reviewed_recordings(sheet, tmp_path)

    for row in rows[:2]:
        row.update(room_tone_confirmed=True, contains_speech_or_music=False, reviewer="reviewer-a")
    rows[2].update(room_tone_confirmed=True, contains_speech_or_music=True, reviewer="reviewer-b")
    sheet.write_text(json.dumps(document), encoding="utf-8")
    inventory = room_tone.reviewed_recordings(sheet, tmp_path)
    assert len(inventory) == 2
    assert {row.kind for row in inventory} == {"silence"}
    assert {row.source for row in inventory} == {"but-reverbdb"}
    assert all(not row.allowed_hosted and row.split is None for row in inventory)
    assert len({row.session for row in inventory}) == 2
    assert len(set(groups_for(inventory).values())) == 1
    assert {row.split for row in assign_splits(inventory)} == {"dev"}

    rows[0]["samples"] += 1
    sheet.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(ValueError, match="pinned review"):
        room_tone.reviewed_recordings(sheet, tmp_path)

    rows[0]["samples"] -= 1
    sheet.write_text(json.dumps(document), encoding="utf-8")
    (source / "session-a.wav").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        room_tone.reviewed_recordings(sheet, tmp_path)


def test_demand_admission_links_reviewed_windows_by_room(tmp_path, monkeypatch):
    rows = []
    for room, start in (("OOFFICE", 0), ("OOFFICE", 60_000), ("DLIVING", 0)):
        name = f"{room}-{start}.wav"
        raw = name.encode()
        (tmp_path / name).write_bytes(raw)
        rows.append(
            {
                "room": room,
                "start_ms": start,
                "samples": demand.FRAMES,
                "audio": name,
                "audio_sha256": sha256(raw).hexdigest(),
                **dict.fromkeys(room_tone.REVIEW_FIELDS),
            }
        )
    document = {"recordings": rows}
    canonical = json.dumps(document, sort_keys=True, separators=(",", ":")).encode()
    monkeypatch.setattr(demand, "REVIEW_CONTENT_SHA256", sha256(canonical).hexdigest())
    sheet = tmp_path / "review.json"
    sheet.write_text(json.dumps(document), encoding="utf8")
    with pytest.raises(ValueError, match="no clips"):
        demand.reviewed_recordings(sheet, tmp_path)

    for row in rows:
        row.update(
            room_tone_confirmed=True, contains_speech_or_music=False, reviewer="test-reviewer"
        )
    sheet.write_text(json.dumps(document), encoding="utf8")
    frozen = assign_splits(demand.reviewed_recordings(sheet, tmp_path))
    assert {row.split for row in frozen} == {"dev", "test"}
    assert frozen[0].split == frozen[1].split
    assert frozen[0].split != frozen[2].split
    assert all(
        row.kind == "silence" and row.seconds == 60 and not row.allowed_hosted for row in frozen
    )
