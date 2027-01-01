"""Content-addressed local research cache for raw text, generations and directions (RFC-011)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import numpy as np

DEFAULT_CACHE_ROOT = Path(__file__).resolve().parents[2] / ".cache"


def text_sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def normalized_fingerprint(text: str) -> str:
    return hashlib.sha256(" ".join(text.casefold().split()).encode("utf-8")).hexdigest()


class ResearchCache:
    """Local-only content-addressed store for raw research text and numeric artifacts."""

    def __init__(self, root: Path = DEFAULT_CACHE_ROOT) -> None:
        self.root = Path(root)
        self.blobs_dir = self.root / "blobs"
        self.records_dir = self.root / "records"
        self.directions_dir = self.root / "directions"
        self.keys_dir = self.root / "blind_keys"

    def _blob_path(self, digest: str) -> Path:
        if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
            raise ValueError(f"Invalid SHA-256 digest: {digest!r}")
        return self.blobs_dir / digest[:2] / f"{digest}.txt"

    def put_text(self, text: str) -> str:
        digest = text_sha256(text)
        path = self._blob_path(digest)
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(path)
        return digest

    def get_text(self, digest: str) -> str:
        path = self._blob_path(digest)
        text = path.read_text(encoding="utf-8")
        if text_sha256(text) != digest:
            raise ValueError(f"Corrupt research cache blob: {digest}")
        return text

    def has_text(self, digest: str) -> bool:
        return self._blob_path(digest).is_file()

    def record_path(self, namespace: str, name: str) -> Path:
        return self.records_dir / namespace / f"{name}.jsonl"

    def append_record(self, namespace: str, name: str, record: dict[str, Any]) -> Path:
        path = self.record_path(namespace, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, sort_keys=True, ensure_ascii=False) + "\n")
        return path

    def iter_records(self, namespace: str, name: str) -> Iterator[dict[str, Any]]:
        path = self.record_path(namespace, name)
        if not path.is_file():
            return
        with path.open("r", encoding="utf-8") as handle:
            for line in handle:
                if line.strip():
                    yield json.loads(line)

    def save_direction(
        self,
        name: str,
        arrays: dict[str, np.ndarray],
        manifest: dict[str, Any],
    ) -> tuple[Path, Path]:
        self.directions_dir.mkdir(parents=True, exist_ok=True)
        npz_path = self.directions_dir / f"{name}.npz"
        manifest_path = self.directions_dir / f"{name}.manifest.json"
        np.savez(npz_path, **arrays)
        with npz_path.open("rb") as handle:
            npz_sha = hashlib.file_digest(handle, "sha256").hexdigest()
        full_manifest = {**manifest, "arrays_sha256": npz_sha, "arrays_file": npz_path.name}
        manifest_path.write_text(
            json.dumps(full_manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
        return npz_path, manifest_path

    def load_direction(self, name: str) -> tuple[dict[str, np.ndarray], dict[str, Any]]:
        npz_path = self.directions_dir / f"{name}.npz"
        manifest_path = self.directions_dir / f"{name}.manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        with npz_path.open("rb") as handle:
            actual_sha = hashlib.file_digest(handle, "sha256").hexdigest()
        if actual_sha != manifest["arrays_sha256"]:
            raise ValueError(f"Direction artifact digest mismatch for {name}")
        with np.load(npz_path) as data:
            arrays = {key: np.array(data[key]) for key in data.files}
        return arrays, manifest
