"""Pinned research model copies, digest verification and backend memory caps (RFC-011)."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

PACKAGE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_PINS_PATH = (
    PACKAGE_ROOT / "pins.yaml"
    if (PACKAGE_ROOT / "pins.yaml").is_file()
    else Path(__file__).resolve().parent / "pins.yaml"
)
MANIFEST_SUFFIXES = frozenset({".json", ".model", ".txt", ".jinja"})


@dataclass(frozen=True)
class ModelPin:
    repo: str
    revision: str
    files_sha256: dict[str, str]

    @property
    def dirname(self) -> str:
        return f"{self.repo.split('/')[-1]}-{self.revision[:8]}"


@dataclass(frozen=True)
class PairPin:
    name: str
    family: str
    precision: str
    bits: int
    matches_deep_v4_pair: bool
    base: ModelPin
    instruct: ModelPin


@dataclass(frozen=True)
class PinsConfig:
    memory_caps_gib: dict[str, int]
    pairs: dict[str, PairPin]


def load_pins(path: Path = DEFAULT_PINS_PATH) -> PinsConfig:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    caps = {str(k): int(v) for k, v in raw["memory_caps_gib"].items()}
    pairs: dict[str, PairPin] = {}
    for name, cfg in raw["pairs"].items():
        base = ModelPin(
            repo=cfg["base"]["repo"],
            revision=cfg["base"]["revision"],
            files_sha256={str(k): str(v) for k, v in (cfg["base"].get("files_sha256") or {}).items()},
        )
        instruct = ModelPin(
            repo=cfg["instruct"]["repo"],
            revision=cfg["instruct"]["revision"],
            files_sha256={
                str(k): str(v) for k, v in (cfg["instruct"].get("files_sha256") or {}).items()
            },
        )
        pairs[name] = PairPin(
            name=name,
            family=str(cfg["family"]),
            precision=str(cfg["precision"]),
            bits=int(cfg["bits"]),
            matches_deep_v4_pair=bool(cfg.get("matches_deep_v4_pair", False)),
            base=base,
            instruct=instruct,
        )
    return PinsConfig(memory_caps_gib=caps, pairs=pairs)


def directory_manifest(directory: Path) -> dict[str, str]:
    """Compute SHA-256 digests matching engine.deep.weight_manifest rules for one model dir."""
    root = Path(directory)
    files = sorted(root.glob("*.safetensors"))
    if not files:
        raise ValueError(f"No safetensors weights in {root}")
    files.extend(
        f for f in sorted(root.iterdir()) if f.is_file() and f.suffix in MANIFEST_SUFFIXES
    )
    hashes: dict[str, str] = {}
    for file in files:
        with file.open("rb") as stream:
            hashes[file.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def manifest_sha256(manifest: dict[str, Any]) -> str:
    canonical = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def verify_model_dir(directory: Path, pin: ModelPin) -> dict[str, str]:
    """Verify every pinned file digest in ``directory`` and return its full directory manifest."""
    actual = directory_manifest(directory)
    for filename, expected in pin.files_sha256.items():
        got = actual.get(filename)
        if got != expected:
            raise ValueError(
                f"Digest mismatch for {pin.repo}@{pin.revision} file {filename}: "
                f"expected {expected}, got {got}"
            )
    return actual


def verify_pair_against_deep_v4(
    base_dir: Path,
    instruct_dir: Path,
    pins: PinsConfig | None = None,
) -> dict[str, dict[str, str]]:
    """Verify a 4-bit Qwen2.5-7B research copy matches Deep v4's observer/performer digests."""
    cfg = pins or load_pins()
    pair = cfg.pairs["qwen25-7b-q4"]
    return {
        "PAIR_OBSERVER": verify_model_dir(base_dir, pair.base),
        "PAIR_PERFORMER": verify_model_dir(instruct_dir, pair.instruct),
    }


def fetch_model(pin: ModelPin, cache_root: Path, *, allow_existing: bool = True) -> Path:
    """Fetch a separately pinned copy into ``cache_root/models/`` and verify pinned digests."""
    from huggingface_hub import snapshot_download

    dest = Path(cache_root) / "models" / pin.dirname
    dest.parent.mkdir(parents=True, exist_ok=True)
    if not (allow_existing and dest.is_dir() and list(dest.glob("*.safetensors"))):
        snapshot_download(
            pin.repo,
            revision=pin.revision,
            local_dir=dest,
            allow_patterns=[
                "*.safetensors",
                "*.json",
                "*.model",
                "*.txt",
                "*.jinja",
                "LICENSE*",
                "README.md",
            ],
            ignore_patterns=["*/*"],
        )
    verify_model_dir(dest, pin)
    return dest


def fetch_pair(
    pair_name: str,
    cache_root: Path,
    *,
    pins: PinsConfig | None = None,
) -> tuple[Path, Path, dict[str, Any]]:
    """Fetch and verify both base and instruct copies for ``pair_name``."""
    cfg = pins or load_pins()
    if pair_name not in cfg.pairs:
        raise KeyError(f"Unknown pinned pair {pair_name!r}; expected one of {sorted(cfg.pairs)}")
    pair = cfg.pairs[pair_name]
    base_dir = fetch_model(pair.base, cache_root)
    instruct_dir = fetch_model(pair.instruct, cache_root)
    base_manifest = directory_manifest(base_dir)
    instruct_manifest = directory_manifest(instruct_dir)
    receipt = {
        "pair": pair.name,
        "family": pair.family,
        "precision": pair.precision,
        "bits": pair.bits,
        "matches_deep_v4_pair": pair.matches_deep_v4_pair,
        "base": {
            "repo": pair.base.repo,
            "revision": pair.base.revision,
            "manifest_sha256": manifest_sha256(base_manifest),
            "files_sha256": base_manifest,
        },
        "instruct": {
            "repo": pair.instruct.repo,
            "revision": pair.instruct.revision,
            "manifest_sha256": manifest_sha256(instruct_manifest),
            "files_sha256": instruct_manifest,
        },
    }
    return base_dir, instruct_dir, receipt


def apply_memory_cap(backend: str | None = None, *, pins: PinsConfig | None = None) -> int | None:
    """Apply the configured MLX memory cap on Metal (18 GiB) or CUDA (23 GiB default)."""
    import mlx.core as mx
    from vibechecker_engine.backends.mlx import select_device

    cfg = pins or load_pins()
    if backend is None:
        selected, _ = select_device()
    else:
        selected = backend
    env_override = os.getenv("VIBECHECKER_STEER_MEMORY_CAP_GIB")
    cap_gib = int(env_override) if env_override else cfg.memory_caps_gib.get(selected)
    if cap_gib is None:
        return None
    cap_bytes = cap_gib * 1024**3
    mx.set_memory_limit(cap_bytes)
    if selected in {"mlx-metal", "mlx-cuda"}:
        mx.set_cache_limit(512 * 1024**2)
    return cap_bytes


def backend_label(precision: str, device: str | None = None) -> str:
    """Return canonical RFC-011 backend label (mlx-metal-q4, mlx-cuda-q4, mlx-cuda-bf16, mlx-cpu)."""
    if device is None:
        from vibechecker_engine.backends.mlx import select_device

        device, _ = select_device()
    if device == "mlx-cpu":
        return "mlx-cpu"
    if device not in {"mlx-metal", "mlx-cuda"}:
        raise ValueError(f"Unsupported device {device!r}")
    if precision not in {"q4", "bf16"}:
        raise ValueError(f"Unsupported precision {precision!r}")
    return f"{device}-{precision}"
