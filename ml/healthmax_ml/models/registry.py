"""Versioned model artifacts on disk.

Layout::

    <root>/<model_name>/<version>/metadata.json   (metrics, provenance, file checksums)
    <root>/<model_name>/<version>/*.joblib|*.onnx|*.json
    <root>/<model_name>/CURRENT                    (the version served by default)

Every file listed in ``metadata.json["files"]`` is SHA-256 verified before loading;
joblib files are pickles, so loading an unverified file would allow code execution.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class ArtifactError(RuntimeError):
    pass


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def new_version() -> str:
    return datetime.now(UTC).strftime("%Y%m%dT%H%MZ")


def write_version(root: Path, name: str, version: str, metadata: dict[str, Any], set_current: bool = True) -> Path:
    vdir = root / name / version
    files = {p.name: sha256(p) for p in sorted(vdir.iterdir()) if p.is_file() and p.name != "metadata.json"}
    metadata = {**metadata, "name": name, "version": version, "files": files}
    (vdir / "metadata.json").write_text(json.dumps(metadata, indent=2, default=str))
    if set_current:
        (root / name / "CURRENT").write_text(version)
    return vdir


class ArtifactStore:
    def __init__(self, root: Path):
        self.root = Path(root)

    def current_version(self, name: str) -> str | None:
        p = self.root / name / "CURRENT"
        return p.read_text().strip() if p.exists() else None

    def metadata(self, name: str, version: str | None = None) -> dict[str, Any]:
        version = version or self.current_version(name)
        if version is None:
            raise ArtifactError(f"No trained '{name}' model found in {self.root}")
        path = self.root / name / version / "metadata.json"
        if not path.exists():
            raise ArtifactError(f"Model '{name}' version '{version}' not found")
        return json.loads(path.read_text())

    def verified_path(self, name: str, filename: str, version: str | None = None) -> Path:
        meta = self.metadata(name, version)
        expected = meta.get("files", {}).get(filename)
        path = self.root / name / meta["version"] / filename
        if expected is None or not path.exists():
            raise ArtifactError(f"{filename} is not part of model '{name}' {meta['version']}")
        actual = sha256(path)
        if actual != expected:
            raise ArtifactError(f"Checksum mismatch for {name}/{meta['version']}/{filename}; refusing to load")
        return path

    def load_joblib(self, name: str, filename: str, version: str | None = None) -> Any:
        import joblib

        return joblib.load(self.verified_path(name, filename, version))

    def load_json(self, name: str, filename: str, version: str | None = None) -> Any:
        return json.loads(self.verified_path(name, filename, version).read_text())

    def onnx_session(self, name: str, filename: str, version: str | None = None) -> Any:
        import onnxruntime as ort

        # Health-data service: never emit runtime telemetry.
        if hasattr(ort, "disable_telemetry_events"):
            ort.disable_telemetry_events()
        return ort.InferenceSession(
            str(self.verified_path(name, filename, version)), providers=["CPUExecutionProvider"]
        )
