"""Tests for storage_capacity.py with SYNTHETIC /dir/status and /vol/status fixtures
(run: python scripts/backup/test_storage_capacity.py). No container is contacted."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import storage_capacity as sc

SCRIPT = [sys.executable, str(Path(__file__).resolve().parent / "storage_capacity.py")]
MB = 1024 * 1024
BUCKET = "healthmax-documents"


def dir_status(slots_max: int, used: int) -> dict:
    return {
        "Topology": {
            "Max": slots_max,
            "Free": slots_max - used,
            "DataCenters": [{"Racks": [{"DataNodes": [{"Url": "127.0.0.1:8080", "Volumes": used, "Max": slots_max}]}]}],
        }
    }


def vol_status(sizes_mb: list[int], other: int = 0) -> dict:
    vols = [{"Id": i + 1, "Collection": BUCKET, "Size": s * MB} for i, s in enumerate(sizes_mb)]
    vols += [{"Id": 100 + i, "Collection": "", "Size": 1000} for i in range(other)]
    return {"Volumes": {"DataCenters": {"DefaultDataCenter": {"DefaultRack": {"127.0.0.1:8080": vols}}}}}


def cap(slots_max: int, sizes_mb: list[int], other: int = 0) -> sc.Capacity:
    used = len(sizes_mb) + other
    base = sc.parse_status(dir_status(slots_max, used), BUCKET, 512 * MB)
    return sc.merge_volume_status(base, vol_status(sizes_mb, other), BUCKET)


failures = 0


def check(name: str, ok: bool) -> None:
    global failures
    print(("PASS " if ok else "FAIL ") + name)
    failures += 0 if ok else 1


# The live situation found on 2026-11-26: 8/8 slots, 7 small bucket volumes + 1 default volume.
c = cap(8, [1, 1, 1, 1, 1, 1, 1], other=1)
check("live-like store: 0 free slots", c.slots_free == 0)
check("live-like store: bucket max = 7 x 512 MB", c.bucket_max_bytes == 7 * 512 * MB)
check("live-like store: ok (almost empty)", sc.classify(c, 0.25, 0.10)[1] == "ok")

c = cap(8, [500] * 7, other=1)
check("full volumes and no free slots: critical", sc.classify(c, 0.25, 0.10) == (2, "critical"))
c = cap(8, [400] * 7, other=1)
check("~22% left: warning", sc.classify(c, 0.25, 0.10) == (1, "warning"))
c = cap(100, [500] * 7, other=1)
check("free slots count as capacity: ok", sc.classify(c, 0.25, 0.10)[1] == "ok" and c.slots_free == 92)
check("empty store: ratio 1", cap(8, [], 0).remaining_ratio == 1.0)

try:
    sc.classify(c, 0.1, 0.25)
    check("inverted thresholds refused", False)
except ValueError:
    check("inverted thresholds refused", True)
try:
    sc.parse_status({"unexpected": 1}, BUCKET, 512 * MB)
    check("unexpected status shape refused", False)
except ValueError:
    check("unexpected status shape refused", True)

try:
    sc.parse_status(dir_status(0, 0), BUCKET, 512 * MB)
    check("0 slots (volume server not registered) is UNKNOWN, not critical", False)
except ValueError:
    check("0 slots (volume server not registered) is UNKNOWN, not critical", True)

text = sc.metrics_text(cap(8, [400] * 7, 1), 0.25, 0.10, 1_700_000_000)
check("metrics: LF only, one TYPE per value", "\r" not in text and text.count("# TYPE") == 9)
check("metrics: thresholds exported", "healthmax_objectstore_capacity_warning_ratio 0.25" in text)

with tempfile.TemporaryDirectory() as d:
    p = Path(d)
    (p / "dir.json").write_text(json.dumps(dir_status(8, 8)))
    (p / "vol.json").write_text(json.dumps(vol_status([500] * 7, 1)))
    r = subprocess.run(
        [*SCRIPT, "--status-file", str(p / "dir.json"), "--vol-status-file", str(p / "vol.json"), "--out", str(p)],
        capture_output=True,
        text=True,
    )
    check("CLI: exit 2 when critical", r.returncode == 2 and "CRITICAL" in r.stdout)
    prom = (p / "metrics" / "healthmax_objectstore.prom").read_bytes()
    check("CLI: textfile written with LF", b"\r" not in prom and b"slots_free 0" in prom)
    (p / "bad.json").write_text("{}")
    r = subprocess.run([*SCRIPT, "--status-file", str(p / "bad.json"), "--no-metrics"], capture_output=True, text=True)
    check("CLI: exit 3 and no traceback on unreadable status", r.returncode == 3 and "Traceback" not in r.stderr)

print(f"{'FAILED' if failures else 'OK'}: {failures} failure(s)")
sys.exit(1 if failures else 0)
