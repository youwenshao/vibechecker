import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError
from vibechecker_eval import asr_runtime as evaluator_runtime
from vibechecker_eval.registry import sha256
from vibechecker_media import asr_runtime
from vibechecker_media.asr import AsrError
from vibechecker_media.azure_speech import AZURE_CANDIDATE, AZURE_PROFILE
from vibechecker_media.deepgram import NOVA_3_REVISION
from vibechecker_media.soniox import SONIOX_REVISION
from vibechecker_media.speechmatics import SPEECHMATICS_PROFILE


def test_verified_runtime_checks_the_config_and_each_installed_weight(tmp_path, monkeypatch):
    monkeypatch.setattr(asr_runtime, "version", lambda _package: "test")
    monkeypatch.setattr(
        asr_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    settings = asr_runtime.Settings(candidate="parakeet-tdt-0.6b-v2", parakeet_threads=2)
    model = tmp_path / "weights"
    model.mkdir()
    for name in asr_runtime._FILES[settings.candidate]:
        (model / name).write_text(name, encoding="utf8")
    configuration = tmp_path / "asr-runtime.json"
    configuration.write_text(json.dumps(asr_runtime.capture(settings, model)), encoding="utf8")
    artifact = sha256(configuration)
    assert asr_runtime.read_verified(configuration, artifact, model) == settings
    with pytest.raises(ValueError, match="checksum differs"):
        asr_runtime.read_verified(configuration, "a" * 64, model)
    (model / "encoder-model.int8.onnx").write_bytes(b"replacement")
    with pytest.raises(ValueError, match="weights differ"):
        asr_runtime.read_verified(configuration, artifact, model)


def test_nova3_snapshot_requires_revision_and_opt_out(monkeypatch):
    monkeypatch.setattr(asr_runtime, "version", lambda _package: "test")
    monkeypatch.setattr(
        asr_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    settings = asr_runtime.Settings(candidate="nova-3", zero_retention=True)
    snapshot = asr_runtime.capture(settings, None)
    assert snapshot["provider_revision"] == NOVA_3_REVISION
    assert asr_runtime.parse_snapshot(json.dumps(snapshot).encode())[0] == settings
    assert asr_runtime.serving_profile(settings) == "hosted"

    with pytest.raises(ValueError, match="settings"):
        asr_runtime.capture(asr_runtime.Settings(candidate="nova-3"), None)
    snapshot["provider_revision"]["uuid"] = "different"
    with pytest.raises(ValueError, match="revision or retention"):
        asr_runtime.parse_snapshot(json.dumps(snapshot).encode())


def test_soniox_snapshot_preserves_async_storage_and_evaluator_profile(monkeypatch):
    monkeypatch.setattr(asr_runtime, "version", lambda _package: "test")
    monkeypatch.setattr(
        asr_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    settings = asr_runtime.Settings(candidate="soniox-async-v6")
    snapshot = asr_runtime.capture(settings, None)
    assert snapshot["provider_revision"] == SONIOX_REVISION
    assert asr_runtime.parse_snapshot(json.dumps(snapshot).encode())[0] == settings
    assert asr_runtime.serving_profile(settings) is None

    snapshot["settings"]["zero_retention"] = True
    with pytest.raises(ValueError, match="revision or retention"):
        asr_runtime.parse_snapshot(json.dumps(snapshot).encode())


def test_speechmatics_snapshot_keeps_unreported_revision_out_of_serving_profiles(monkeypatch):
    monkeypatch.setattr(asr_runtime, "version", lambda _package: "test")
    monkeypatch.setattr(
        asr_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    settings = asr_runtime.Settings(candidate="speechmatics-enhanced")
    snapshot = asr_runtime.capture(settings, None)
    assert snapshot["provider_revision"] == SPEECHMATICS_PROFILE
    assert snapshot["provider_revision"]["model_revision"] == "unreported"
    assert asr_runtime.parse_snapshot(json.dumps(snapshot).encode())[0] == settings
    assert asr_runtime.serving_profile(settings) is None

    snapshot["provider_revision"]["operating_point"] = "standard"
    with pytest.raises(ValueError, match="revision or retention"):
        asr_runtime.parse_snapshot(json.dumps(snapshot).encode())


def test_azure_snapshot_requires_region_and_preserves_existing_settings_shape(monkeypatch):
    monkeypatch.setattr(asr_runtime, "version", lambda _package: "test")
    monkeypatch.setattr(
        asr_runtime.subprocess, "run", lambda *_, **__: SimpleNamespace(stdout="ffmpeg test\n")
    )
    settings = asr_runtime.Settings(candidate=AZURE_CANDIDATE, azure_region="eastus")
    snapshot = asr_runtime.capture(settings, None)
    assert snapshot["settings"]["azure_region"] == "eastus"
    assert snapshot["provider_revision"] == AZURE_PROFILE
    assert asr_runtime.parse_snapshot(json.dumps(snapshot).encode())[0] == settings
    assert asr_runtime.serving_profile(settings) is None
    with pytest.raises(ValidationError):
        asr_runtime.Settings(candidate=AZURE_CANDIDATE)
    with pytest.raises(ValidationError):
        asr_runtime.Settings(candidate=AZURE_CANDIDATE, azure_region="eastus.example.invalid")
    assert "azure_region" not in asr_runtime.Settings(candidate="scribe-v3").model_dump()


def test_azure_region_cli_accepts_the_configured_value_or_explicit_override(tmp_path, monkeypatch):
    args = SimpleNamespace(
        candidate=AZURE_CANDIDATE,
        azure_region=None,
        device="cpu",
        precision="int8",
        parakeet_threads=None,
        zero_retention=False,
    )
    monkeypatch.setenv("AZURE_SPEECH_REGION", "westeurope")
    assert evaluator_runtime.settings_from_args(args).azure_region == "westeurope"
    args.azure_region = "eastus"
    assert evaluator_runtime.settings_from_args(args).azure_region == "eastus"
    args.azure_region = None
    monkeypatch.delenv("AZURE_SPEECH_REGION")
    monkeypatch.chdir(tmp_path)
    with pytest.raises(AsrError, match="^missing_azure_region$"):
        evaluator_runtime.settings_from_args(args)
    (tmp_path / ".env.local").write_text("AZURE_SPEECH_REGION=southeastasia\n", encoding="utf8")
    assert evaluator_runtime.settings_from_args(args).azure_region == "southeastasia"
