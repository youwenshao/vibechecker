"""Tests for research/steer scaffolding: pins, cache, report guard and CLI."""

import hashlib
import json

import numpy as np
import pytest

from vibechecker_steer.cache import ResearchCache, text_sha256
from vibechecker_steer.cli import main as cli_main
from vibechecker_steer.models import (
    ModelPin,
    directory_manifest,
    load_pins,
    verify_model_dir,
)
from vibechecker_steer.reports import (
    SCHEMA_VERSION,
    ReportTextLeakError,
    validate_report,
    write_report,
)


def _valid_report(**overrides):
    base = {
        "schema_version": SCHEMA_VERSION,
        "study": "pilot-signature-stability",
        "backend": "mlx-metal-q4",
        "code_revision": "64016d0",
        "manifest_sha256": "a" * 64,
        "models": {"base": "fd815ff0", "instruct": "c26a38f6"},
        "seeds": [42, 43],
        "duration_seconds": 12.5,
        "metrics": {
            "n_prefixes": 25,
            "layer_cosines": [0.93, 0.95],
            "mean_cosine": 0.94,
        },
    }
    base.update(overrides)
    return base


def test_pins_yaml_contains_expected_pairs_and_deep_v4_digests():
    cfg = load_pins()
    assert cfg.memory_caps_gib["mlx-metal"] == 18
    assert cfg.memory_caps_gib["mlx-cuda"] == 23
    assert {"qwen25-7b-q4", "qwen25-7b-bf16", "smollm2-135m"} <= set(cfg.pairs)
    q4 = cfg.pairs["qwen25-7b-q4"]
    assert q4.matches_deep_v4_pair is True
    assert q4.base.files_sha256["model.safetensors"].startswith("7a2b3628")
    assert q4.instruct.files_sha256["model.safetensors"].startswith("86110f36")


def test_verify_model_dir_checks_digests(tmp_path):
    model_dir = tmp_path / "m"
    model_dir.mkdir()
    weights = model_dir / "model.safetensors"
    weights.write_bytes(b"fake-weights")
    (model_dir / "config.json").write_text('{"model_type": "qwen2"}', encoding="utf-8")
    digest = hashlib.sha256(b"fake-weights").hexdigest()

    pin = ModelPin(repo="org/m", revision="12345678", files_sha256={"model.safetensors": digest})
    manifest = verify_model_dir(model_dir, pin)
    assert manifest == directory_manifest(model_dir)

    bad_pin = ModelPin(repo="org/m", revision="12345678", files_sha256={"model.safetensors": "0" * 64})
    with pytest.raises(ValueError, match="Digest mismatch"):
        verify_model_dir(model_dir, bad_pin)


def test_research_cache_blobs_records_and_directions(tmp_path):
    cache = ResearchCache(tmp_path / ".cache")
    digest = cache.put_text("Essay text stays local in the cache.")
    assert digest == text_sha256("Essay text stays local in the cache.")
    assert cache.has_text(digest)
    assert cache.get_text(digest) == "Essay text stays local in the cache."

    cache.append_record("pilots", "gen", {"prefix_sha256": digest, "seed": 42})
    rows = list(cache.iter_records("pilots", "gen"))
    assert rows == [{"prefix_sha256": digest, "seed": 42}]

    arr = np.array([[1.0, 0.0], [0.0, 1.0]], dtype=np.float32)
    cache.save_direction("sig-test", {"layer_0": arr}, {"n": 25, "precision": "q4"})
    loaded, manifest = cache.load_direction("sig-test")
    assert np.allclose(loaded["layer_0"], arr)
    assert manifest["n"] == 25


def test_report_writer_accepts_numeric_and_rejects_free_text(tmp_path):
    report = _valid_report()
    out = tmp_path / "pilot.json"
    digest = write_report(report, out)
    assert len(digest) == 64
    assert json.loads(out.read_text(encoding="utf-8"))["study"] == "pilot-signature-stability"

    # Rejects prose strings anywhere inside metrics
    with pytest.raises(ReportTextLeakError):
        validate_report(_valid_report(metrics={"note": "This essay leaked into the report."}))

    # Rejects forbidden field names even with single-token values
    with pytest.raises(ReportTextLeakError):
        validate_report(_valid_report(metrics={"essay": "singleword"}))

    # Rejects NaN / Inf
    with pytest.raises(ReportTextLeakError):
        validate_report(_valid_report(metrics={"auroc": float("nan")}))

    # Rejects unknown backend
    with pytest.raises(ValueError, match="Invalid backend"):
        validate_report(_valid_report(backend="torch-cuda-bf16"))


def test_cli_models_list_and_report_validate(tmp_path, capsys):
    assert cli_main(["models", "list"]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert "qwen25-7b-q4" in listed

    report_path = tmp_path / "r.json"
    write_report(_valid_report(), report_path)
    assert cli_main(["report", str(report_path)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["valid"] is True
