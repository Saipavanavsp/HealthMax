#!/usr/bin/env python3
"""Send SIMULATED readings to HealthMax with a linked-device key (a stand-in for a real device).

Every reading is sent with ``source = simulated_device`` and is stored and labelled as simulated. The values are
made up by this script (a fixed seed by default) and describe no real person.

Usage (local development; the key comes from My Devices -> Link a device):

    python scripts/device/send_simulated_readings.py --server http://localhost:3000 --key hmd_...
    # or set the key in the environment so it is not in your shell history:
    set HEALTHMAX_DEVICE_KEY=hmd_...      (PowerShell: $env:HEALTHMAX_DEVICE_KEY="hmd_...")
    python scripts/device/send_simulated_readings.py --server http://localhost:3000

Only the standard library is used. The key is sent in the ``X-Device-Key`` header and is never printed. Plain
``http://`` is refused except for localhost.
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime, timedelta
from urllib.parse import urlparse

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def readings(hours: int, seed: int) -> list[dict[str, object]]:
    rng = random.Random(seed)  # noqa: S311 - simulated demo values, not security
    now = datetime.now(UTC).replace(second=0, microsecond=0)
    out: list[dict[str, object]] = []
    for h in range(hours, 0, -1):
        at = (now - timedelta(hours=h)).isoformat().replace("+00:00", "Z")
        out.append({"metric_type": "heart_rate", "value": rng.randint(62, 88), "unit": "bpm", "measured_at": at})
        out.append({"metric_type": "spo2", "value": rng.randint(95, 99), "unit": "%", "measured_at": at})
        out.append({"metric_type": "steps", "value": rng.randint(0, 900), "measured_at": at})
    return out


def send(server: str, key: str, batch: list[dict[str, object]]) -> dict[str, object]:
    body = json.dumps({"source": "simulated_device", "measurements": batch}).encode()
    req = urllib.request.Request(
        server.rstrip("/") + "/api/v1/devices/ingest",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "X-Device-Key": key, "User-Agent": "healthmax-device-test/1"},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        return dict(json.loads(res.read()))


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--server", default="http://localhost:3000", help="HealthMax address (frontend or API)")
    p.add_argument("--key", default=os.environ.get("HEALTHMAX_DEVICE_KEY"), help="device key (or HEALTHMAX_DEVICE_KEY)")
    p.add_argument("--hours", type=int, default=24, help="hours of hourly readings to send (1-168)")
    p.add_argument("--seed", type=int, default=20261228)
    a = p.parse_args()
    if not a.key:
        print("A device key is needed: --key or HEALTHMAX_DEVICE_KEY.", file=sys.stderr)
        return 2
    u = urlparse(a.server)
    if u.scheme not in ("http", "https") or (u.scheme == "http" and u.hostname not in LOCAL_HOSTS):
        print("Use https:// (plain http is only allowed for localhost).", file=sys.stderr)
        return 2
    data = readings(max(1, min(a.hours, 168)), a.seed)
    try:
        for i in range(0, len(data), 500):
            r = send(a.server, a.key, data[i : i + 500])
            print(
                f"Sent {len(data[i : i + 500])} simulated readings: {r['created']} added, "
                f"{r['duplicates']} already saved, {r['rejected']} rejected."
            )
    except urllib.error.HTTPError as e:
        try:
            msg = json.loads(e.read())["error"]["message"]
        except Exception:
            msg = e.reason
        print(f"The server refused the readings ({e.code}): {msg}", file=sys.stderr)
        return 1
    except urllib.error.URLError as e:
        print(f"Could not reach {a.server}: {e.reason}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
