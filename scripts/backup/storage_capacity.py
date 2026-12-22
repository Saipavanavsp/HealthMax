"""Object-store capacity check (SeaweedFS volume slots and the document bucket's remaining space), finding SW-1.

    python scripts/backup/storage_capacity.py                      # live project; prints a summary
    python scripts/backup/storage_capacity.py --warning 0.25 --critical 0.10
    python scripts/backup/storage_capacity.py --status-file status.json   # offline, from a saved /dir/status

SeaweedFS gives each collection (bucket) its own volumes, each up to -master.volumeSizeLimitMB, and a volume server
holds at most -volume.max volumes (SEAWEEDFS_VOLUME_MAX, default 8). Once every slot is allocated, a bucket can only
grow inside its existing volumes and a new bucket cannot store anything. This script reads the master's
/dir/status (read-only, inside the objectstore container, no credentials) and reports:

  * slots: max, used, free
  * the bucket's remaining capacity in bytes and as a fraction of its maximum possible capacity
    (its own volumes plus every free slot, each at the size limit)

It writes backups/metrics/healthmax_objectstore.prom for the node-exporter textfile collector (alerts
HealthMaxObjectStoreCapacityLow / ...Critical / ...CheckStale) and exits 0 (ok), 1 (warning) or 2 (critical),
3 if the store cannot be read. Thresholds are exported with the values, so the alert rules follow them.
Run it on a schedule next to the backup (docs/phase9-observability.md). Reads sizes only; never touches objects.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

DEFAULT_LIMIT_MB = 512  # -master.volumeSizeLimitMB in docker-compose.yml


@dataclass(frozen=True)
class Capacity:
    slots_max: int
    slots_used: int
    bucket_volumes: int
    bucket_used_bytes: int
    volume_limit_bytes: int

    @property
    def slots_free(self) -> int:
        return max(0, self.slots_max - self.slots_used)

    @property
    def bucket_max_bytes(self) -> int:
        return (self.bucket_volumes + self.slots_free) * self.volume_limit_bytes

    @property
    def bucket_remaining_bytes(self) -> int:
        return max(0, self.bucket_max_bytes - self.bucket_used_bytes)

    @property
    def remaining_ratio(self) -> float:
        return self.bucket_remaining_bytes / self.bucket_max_bytes if self.bucket_max_bytes else 0.0


def parse_status(status: dict[str, Any], bucket: str, volume_limit_bytes: int) -> Capacity:
    """Slots from the master's /dir/status (DataNodes carry a volume *count*; per-volume details come from
    /vol/status via merge_volume_status). Raises ValueError on an unexpected shape (never guesses)."""
    topo = status.get("Topology")
    if not isinstance(topo, dict) or "Max" not in topo:
        raise ValueError("no Topology.Max in /dir/status")
    if int(topo["Max"]) <= 0:  # e.g. seconds after a restart, before the volume server has registered
        raise ValueError("no volume server registered yet (0 slots); retry shortly")
    nodes = [n for dc in topo.get("DataCenters") or [] for r in dc.get("Racks") or [] for n in r.get("DataNodes") or []]
    return Capacity(
        slots_max=int(topo["Max"]),
        slots_used=sum(int(n.get("Volumes", 0)) for n in nodes),
        bucket_volumes=0,
        bucket_used_bytes=0,
        volume_limit_bytes=volume_limit_bytes,
    )


def merge_volume_status(cap: Capacity, vol_status: dict[str, Any], bucket: str) -> Capacity:
    """Fill bucket volumes/sizes from /vol/status (DataCenters -> Racks -> nodes -> [volumes])."""
    vols: list[dict[str, Any]] = []
    for dc in (vol_status.get("Volumes", {}).get("DataCenters") or {}).values():
        for rack in dc.values():
            for node_vols in rack.values():
                vols.extend(node_vols or [])
    mine = [v for v in vols if v.get("Collection") == bucket]
    return Capacity(
        slots_max=cap.slots_max,
        slots_used=max(cap.slots_used, len(vols)),
        bucket_volumes=len(mine),
        bucket_used_bytes=sum(int(v.get("Size", 0)) for v in mine),
        volume_limit_bytes=cap.volume_limit_bytes,
    )


def classify(cap: Capacity, warning: float, critical: float) -> tuple[int, str]:
    if not 0 < critical < warning < 1:
        raise ValueError("thresholds must satisfy 0 < critical < warning < 1")
    if cap.remaining_ratio < critical:
        return 2, "critical"
    if cap.remaining_ratio < warning:
        return 1, "warning"
    return 0, "ok"


def metrics_text(cap: Capacity, warning: float, critical: float, now: float) -> str:
    values = {
        "healthmax_objectstore_volume_slots_max": cap.slots_max,
        "healthmax_objectstore_volume_slots_used": cap.slots_used,
        "healthmax_objectstore_volume_slots_free": cap.slots_free,
        "healthmax_objectstore_bucket_used_bytes": cap.bucket_used_bytes,
        "healthmax_objectstore_bucket_remaining_bytes": cap.bucket_remaining_bytes,
        "healthmax_objectstore_bucket_remaining_ratio": round(cap.remaining_ratio, 6),
        "healthmax_objectstore_capacity_warning_ratio": warning,
        "healthmax_objectstore_capacity_critical_ratio": critical,
        "healthmax_objectstore_capacity_check_timestamp_seconds": int(now),
    }
    return "".join(f"# TYPE {k} gauge\n{k} {v}\n" for k, v in values.items())


def write_metrics(root: Path, body: str) -> Path:
    mdir = root / "metrics"
    mdir.mkdir(parents=True, exist_ok=True)
    path = mdir / "healthmax_objectstore.prom"
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(body.encode())  # LF only: the Prometheus text format rejects CRLF
    tmp.replace(path)
    return path


def _fetch(project: str, path: str) -> dict[str, Any]:
    import hm_ops as ops

    p = ops.compose(
        project,
        "exec",
        "-T",
        "objectstore",
        "wget",
        "-q",
        "-O",
        "-",
        f"http://127.0.0.1:9333{path}",
        capture_output=True,
    )
    return json.loads(p.stdout)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--project", default="healthmax")
    ap.add_argument("--bucket", default=os.environ.get("S3_BUCKET", "healthmax-documents"))
    ap.add_argument(
        "--volume-limit-mb", type=int, default=int(os.environ.get("SEAWEEDFS_VOLUME_SIZE_LIMIT_MB", DEFAULT_LIMIT_MB))
    )
    ap.add_argument("--warning", type=float, default=float(os.environ.get("OBJECTSTORE_CAPACITY_WARNING", 0.25)))
    ap.add_argument("--critical", type=float, default=float(os.environ.get("OBJECTSTORE_CAPACITY_CRITICAL", 0.10)))
    ap.add_argument("--status-file", type=Path, help="saved /dir/status JSON (offline use and tests)")
    ap.add_argument("--vol-status-file", type=Path, help="saved /vol/status JSON")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[2] / "backups")
    ap.add_argument("--no-metrics", action="store_true")
    a = ap.parse_args(argv)
    limit = a.volume_limit_mb * 1024 * 1024
    try:
        status = json.loads(a.status_file.read_text()) if a.status_file else _fetch(a.project, "/dir/status")
        cap = parse_status(status, a.bucket, limit)
        vol_status = (
            json.loads(a.vol_status_file.read_text())
            if a.vol_status_file
            else None
            if a.status_file
            else _fetch(a.project, "/vol/status")
        )
        if vol_status is not None:
            cap = merge_volume_status(cap, vol_status, a.bucket)
        code, level = classify(cap, a.warning, a.critical)
    except Exception as exc:
        print(f"objectstore capacity: UNKNOWN ({type(exc).__name__}: {exc})", file=sys.stderr)
        return 3
    print(
        f"objectstore capacity: {level.upper()} - slots {cap.slots_used}/{cap.slots_max} used ({cap.slots_free} free);"
        f" bucket {cap.bucket_volumes} volume(s), {cap.bucket_used_bytes / 1e6:.1f} MB used,"
        f" {cap.bucket_remaining_bytes / 1e9:.2f} GB remaining ({cap.remaining_ratio:.1%});"
        f" thresholds warning {a.warning:.0%}, critical {a.critical:.0%}"
    )
    if not a.no_metrics:
        print("metrics:", write_metrics(a.out, metrics_text(cap, a.warning, a.critical, time.time())))
    return code


if __name__ == "__main__":
    sys.exit(main())
