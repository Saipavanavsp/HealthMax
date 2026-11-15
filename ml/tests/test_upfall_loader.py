"""UP-Fall loader against a fixture written in the dataset's published CSV layout (no real data needed)."""

from __future__ import annotations

import json
from datetime import datetime, timedelta
from pathlib import Path

import numpy as np

from healthmax_ml.datasets import upfall
from healthmax_ml.datasets.download import verify_upfall

POSITIONS = ["Ankle", "RightPocket", "Belt", "Neck", "Wrist"]


def _write_trial(root: Path, s: int, a: int, t: int, fall: bool) -> None:
    d = root / f"Subject{s}" / f"Activity{a}" / f"Trial{t}"
    d.mkdir(parents=True, exist_ok=True)
    h1, h2 = ["TimeStamps"], [""]
    for pos in POSITIONS:
        h1 += [f"{pos}Accelerometer", "", "", f"{pos}AngularVelocity", "", "", f"{pos}Luminosity"]
        h2 += [
            "x-axis (g)",
            "y-axis (g)",
            "z-axis (g)",
            "x-axis (deg/s)",
            "y-axis (deg/s)",
            "z-axis (deg/s)",
            "illuminance (lx)",
        ]
    h1 += [
        "BrainSensor",
        "Infrared1",
        "Infrared2",
        "Infrared3",
        "Infrared4",
        "Infrared5",
        "Infrared6",
        "Subject",
        "Activity",
        "Trial",
    ]
    rows = [",".join(h1), ",".join(h2)]
    t0 = datetime(2018, 7, 4, 12, 0, 0)
    for i in range(200):  # ~10 s at 20 Hz
        ts = (t0 + timedelta(milliseconds=50 * i)).isoformat()
        acc = [0.0, 0.0, 1.0]
        tag = 7
        if fall and 80 <= i < 100:
            tag = a
            acc = [0.0, 0.0, 0.1] if i < 95 else [0.5, 0.2, 4.0]
        elif fall and i >= 100:
            tag, acc = 11, [0.0, 1.0, 0.0]
        imu = []
        for pos in POSITIONS:
            imu += (acc if pos == "Belt" else [0.0, 0.0, 1.0]) + [57.2958, 0.0, 0.0, 0]  # 57.3 deg/s = 1 rad/s
        rows.append(",".join([ts, *map(str, imu), "0", *["0"] * 6, str(s), str(a), str(t), str(tag)]))
    (d / f"Subject{s}Activity{a}Trial{t}.csv").write_text("\n".join(rows) + "\n")


def test_reads_belt_imu_converts_units_and_tags(tmp_path: Path) -> None:
    _write_trial(tmp_path, 1, 1, 1, fall=True)
    rec = upfall.read_trial(tmp_path / "Subject1/Activity1/Trial1/Subject1Activity1Trial1.csv", 1, 1, 1)
    assert rec is not None and rec.fall and rec.signal.shape[1] == 6
    assert 9.5 < rec.duration_s < 10.5  # 20 Hz resampled onto a 50 Hz grid
    assert np.allclose(rec.signal[:, 3], 1.0, atol=1e-3)  # deg/s -> rad/s
    span = rec.fall_span_s()
    assert span is not None and 3.8 < span[0] < 4.2 and 4.7 < span[1] < 5.2
    assert set(np.unique(rec.tags)) == {1, 7, 11}


def test_windows_centre_falls_and_slide_over_daily_activities(tmp_path: Path) -> None:
    for s in (1, 2):
        _write_trial(tmp_path, s, 1, 1, fall=True)
        _write_trial(tmp_path, s, 6, 1, fall=False)
    (tmp_path / "manifest.json").write_text(json.dumps({"files": {}}))
    recs = upfall.load_recordings(tmp_path)
    X, y, subj, kinds = upfall.windows(recs)
    assert X.shape[1:] == (300, 6) and set(subj.tolist()) == {1, 2}
    fall_w = X[y == 1][0]
    peak = int(np.argmax(np.linalg.norm(fall_w[:, :3], axis=1)))
    assert abs(peak - 150) <= 5 and np.linalg.norm(fall_w[peak, :3]) > 3.5  # impact centred in the window
    assert kinds.count("walking") >= 2 and int(y.sum()) == 2


def test_consolidated_file_is_split_into_trials_and_registered(tmp_path: Path) -> None:
    from healthmax_ml.datasets.download import register_upfall_complete

    src = tmp_path / "src"
    for s, a, fall in ((1, 1, True), (2, 6, False), (3, 3, True)):
        _write_trial(src, s, a, 1, fall=fall)
    files = sorted(src.rglob("*.csv"))
    lines = files[0].read_text().splitlines()[:2]
    for f in files:
        lines += f.read_text().splitlines()[2:]
    root = tmp_path / "upfall"
    root.mkdir()
    (root / upfall.COMPLETE_FILE).write_text("\n".join(lines) + "\n")

    register_upfall_complete(root)
    manifest = json.loads((root / "manifest.json").read_text())
    assert manifest["verification"]["trials_present"] == 3 and len(manifest["missing"]) == 558
    recs = upfall.load_recordings(root)
    assert [(r.subject, r.activity, r.fall) for r in recs] == [(1, 1, True), (2, 6, False), (3, 3, True)]
    assert recs[0].fall_span_s() is not None


def test_verify_reports_missing_trials(tmp_path: Path) -> None:
    _write_trial(tmp_path, 1, 1, 1, fall=True)
    report = verify_upfall(tmp_path)
    assert report["trials_present"] == 1 and len(report["missing"]) == 560  # type: ignore[arg-type]
