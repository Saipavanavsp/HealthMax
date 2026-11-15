from __future__ import annotations

from pathlib import Path

import joblib
import numpy as np
import pytest

from healthmax_ml.datasets import mobiact, wisdm
from healthmax_ml.models.registry import ArtifactError, ArtifactStore, write_version


def test_registry_verifies_checksums(tmp_path: Path) -> None:
    vdir = tmp_path / "demo" / "v1"
    vdir.mkdir(parents=True)
    joblib.dump({"w": [1, 2, 3]}, vdir / "model.joblib")
    write_version(tmp_path, "demo", "v1", {"task": "test"})
    store = ArtifactStore(tmp_path)
    assert store.current_version("demo") == "v1"
    assert store.load_joblib("demo", "model.joblib") == {"w": [1, 2, 3]}
    # tamper with the pickle -> refuse to load
    (vdir / "model.joblib").write_bytes(b"not the original")
    with pytest.raises(ArtifactError, match="Checksum mismatch"):
        store.load_joblib("demo", "model.joblib")
    with pytest.raises(ArtifactError):
        store.load_joblib("demo", "other.joblib")
    with pytest.raises(ArtifactError):
        store.metadata("missing")


def test_wisdm_parser_tolerates_malformed_records(tmp_path: Path) -> None:
    # Real WISDM quirks: several records on one line, trailing ';', blank and broken rows.
    lines = []
    for i in range(200):
        lines.append(f"7,Walking,{1_000_000_000 + i * 50_000_000},0.5,9.6,{0.1 * (i % 5)};")
    text = "".join(lines[:100]) + "\n" + "\n".join(lines[100:]) + "\n7,Walking,bad,,;\n\n"
    root = tmp_path / "WISDM_ar_v1.1"
    root.mkdir()
    (root / "WISDM_ar_v1.1_raw.txt").write_text(text)
    rows = wisdm.parse_raw(root / "WISDM_ar_v1.1_raw.txt")
    assert len(rows) == 200
    split = wisdm.load(root)
    assert split.X.shape[1:] == (128, 3) and set(split.y.tolist()) == {0}
    assert abs(float(np.linalg.norm(split.X, axis=2).mean()) - 0.99) < 0.05  # converted to g


def test_mobiact_loader_on_fixture(tmp_path: Path) -> None:
    root = tmp_path / "Annotated Data"
    header = "timestamp,rel_time,acc_x,acc_y,acc_z,gyro_x,gyro_y,gyro_z,azimuth,pitch,roll,label\n"

    def write(code: str, subject: int, fall: bool) -> None:
        d = root / code
        d.mkdir(parents=True, exist_ok=True)
        rows = []
        for i in range(1000):  # 10 s at 100 Hz
            t = i / 100
            z = 9.81
            if fall and 400 <= i < 430:
                z = 1.0
            if fall and i in (430, 431):
                z = 40.0
            rows.append(f"{i},{t},0,0,{z},0,0,0,0,0,0,{code}\n")
        (d / f"{code}_{subject}_1_annotated.csv").write_text(header + "".join(rows))

    write("FOL", 1, True)
    write("STD", 1, False)
    write("WAL", 2, False)
    assert mobiact.available(root)
    X, y, subj, codes = mobiact.load_fall_windows(root)
    assert X.shape[1:] == (300, 6)
    assert y[codes.index("FOL")] == 1 and int(y.sum()) == 1
    assert set(subj.tolist()) == {1, 2}
    fall_win = X[codes.index("FOL")]
    assert np.linalg.norm(fall_win[:, :3], axis=1).max() > 3  # impact preserved, centred, in g
