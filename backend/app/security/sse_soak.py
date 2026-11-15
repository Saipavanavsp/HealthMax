# ruff: noqa: S311, SIM115  (load-test tooling: non-cryptographic randomness, short-lived file reads)
"""Live-stream (Server-Sent Events) stability under concurrent connections (Phase 7).

    python -m app.security.sse_soak --base http://frontend:3000 --streams 50 --seconds 90

One stream per synthetic user (tokens from load_seed.py) through the Next.js proxy. A writer records one reading for
a rotating user every second; each reading must arrive as a ``measurements`` event on that user's stream. Reports
connections established, events expected vs. received, latency from write to event, and unexpected disconnects.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import time
from datetime import UTC, datetime, timedelta

import httpx


async def stream(
    client: httpx.AsyncClient, tok: str, uid: str, stop: float, got: dict[str, list[float]], stats: dict[str, int]
) -> None:
    try:
        async with client.stream(
            "GET",
            "/api/v1/stream",
            headers={"Authorization": f"Bearer {tok}"},
            params={"max_seconds": max(1, int(stop - time.time()) + 5)},
            timeout=None,
        ) as r:
            if r.status_code != 200:
                stats["refused"] += 1
                return
            stats["connected"] += 1
            kind = None
            async for line in r.aiter_lines():
                if line.startswith("event: "):
                    kind = line[7:]
                elif line.startswith("data: ") and kind == "measurements":
                    got[uid].append(time.time())
                elif line.startswith("data: ") and kind == "bye":
                    stats["clean_close"] += 1
                    return
                if time.time() > stop:
                    stats["clean_close"] += 1
                    return
    except (httpx.HTTPError, asyncio.CancelledError) as exc:
        if time.time() < stop:
            stats["dropped"] += 1
            stats.setdefault("drop_errors", 0)
            print("drop:", type(exc).__name__)


async def main_async(a: argparse.Namespace) -> dict[str, object]:
    tokens = json.load(open(a.tokens))[: a.streams]
    got: dict[str, list[float]] = {t["user_id"]: [] for t in tokens}
    sent: dict[str, list[float]] = {t["user_id"]: [] for t in tokens}
    stats = {"connected": 0, "refused": 0, "dropped": 0, "clean_close": 0}
    stop = time.time() + a.seconds
    limits = httpx.Limits(max_connections=a.streams + 10, max_keepalive_connections=a.streams + 10)
    async with httpx.AsyncClient(base_url=a.base, limits=limits) as client:
        tasks = [asyncio.create_task(stream(client, t["access_token"], t["user_id"], stop, got, stats)) for t in tokens]
        await asyncio.sleep(5)  # let every stream connect
        i = 0
        while time.time() < stop - 10:
            t = tokens[i % len(tokens)]
            at = (datetime.now(UTC) - timedelta(seconds=random.randint(0, 3000))).isoformat()
            t_send = time.time()
            r = await client.post(
                "/api/v1/health/measurements",
                headers={"Authorization": f"Bearer {t['access_token']}"},
                json={"metric_type": "steps", "value": 10, "measured_at": at},
            )
            if r.status_code == 201:
                sent[t["user_id"]].append(t_send)
            i += 1
            await asyncio.sleep(1)
        await asyncio.gather(*tasks, return_exceptions=True)
    expected = sum(len(v) for v in sent.values())
    received = 0
    lat: list[float] = []
    for uid, ts in sent.items():
        arr = sorted(got[uid])
        for t0 in ts:
            later = [x for x in arr if x >= t0 - 0.05]
            if later:
                received += 1
                lat.append(later[0] - t0)
                arr.remove(later[0])
    return {
        "streams": a.streams,
        "seconds": a.seconds,
        **stats,
        "events_expected": expected,
        "events_received": received,
        "delivery_latency_ms_p50": round(statistics.median(lat) * 1000) if lat else None,
        "delivery_latency_ms_max": round(max(lat) * 1000) if lat else None,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://frontend:3000")
    ap.add_argument("--streams", type=int, default=50)
    ap.add_argument("--seconds", type=int, default=90)
    ap.add_argument("--tokens", default="app/security/results/load-tokens.json")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    res = asyncio.run(main_async(a))
    print(json.dumps(res, indent=2))
    if a.out:
        json.dump(res, open(a.out, "w"), indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
