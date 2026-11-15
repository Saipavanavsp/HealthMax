"""Sequential latency baseline for the expensive operations (Phase 7): LLM answers, model inference, analysis.

    python -m app.security.latency_probe --api http://backend:8000 --n 5

One synthetic user (from load_seed tokens), one request at a time, so the numbers show the cost of each operation
without contention. Activity and fall-like predictions use the bundled demo recordings with ``store=false`` /
``record=false`` (nothing is written).
"""

from __future__ import annotations

import argparse
import json
import statistics
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx


def timed(c: httpx.Client, method: str, path: str, **kw: Any) -> tuple[float, int]:
    t0 = time.perf_counter()
    r = c.request(method, path, **kw)
    return (time.perf_counter() - t0) * 1000, r.status_code


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--api", default="http://backend:8000")
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--tokens", default="app/security/results/load-tokens.json")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()
    tok = json.load(open(a.tokens))[0]["access_token"]  # noqa: SIM115
    h = {"Authorization": f"Bearer {tok}"}
    c = httpx.Client(base_url=a.api, headers=h, timeout=300)
    out: dict[str, dict[str, Any]] = {}

    def record(name: str, samples: list[tuple[float, int]]) -> None:
        ms = [s[0] for s in samples]
        out[name] = {
            "n": len(ms),
            "ok": sum(1 for s in samples if s[1] < 400),
            "p50_ms": round(statistics.median(ms)),
            "min_ms": round(min(ms)),
            "max_ms": round(max(ms)),
        }
        print(f"{name}: {out[name]}")

    record(
        "document question with LLM (qwen3:8b)",
        [
            timed(c, "POST", "/api/v1/rag/query", json={"question": q, "scope": "all"})
            for q in [
                "What resting heart rate was considered typical?",
                "How many hours did participants sleep?",
                "How long did participants walk each day?",
                "What did the protocol say about hydration?",
                "What was the typical sleep range?",
            ][: a.n]
        ],
    )
    record(
        "document search (embedding + hybrid retrieval)",
        [
            timed(c, "POST", "/api/v1/rag/search", json={"query": "resting heart rate", "scope": "all"})
            for _ in range(a.n)
        ],
    )
    for kind, path, extra in (
        ("har", "/api/v1/activity", {"store": False}),
        ("fall", "/api/v1/fall-detection", {"record": False}),
    ):
        samples = c.get(f"{path}/samples").json()
        if not samples:
            continue
        rec = c.get(f"{path}/samples/{samples[0]['id']}").json()
        body = {
            "recorded_at": (datetime.now(UTC) - timedelta(minutes=5)).isoformat(),
            "sample_rate_hz": rec["sample_rate_hz"],
            "acc_unit": rec["acc_unit"],
            "acc": rec["acc"],
            "gyro": rec.get("gyro") or [],
            "source": "simulated",
            **extra,
        }
        if kind == "fall" and not rec.get("gyro"):
            body.pop("gyro")
        label = "activity recognition inference (ONNX CNN)" if kind == "har" else "fall-like event detection inference"
        record(
            f"{label}, {len(rec['acc'])} samples", [timed(c, "POST", f"{path}/predict", json=body) for _ in range(a.n)]
        )
    record(
        "anomaly analysis (z-score + Isolation Forest + autoencoder)",
        [timed(c, "POST", "/api/v1/anomaly/analyze", json={}) for _ in range(min(a.n, 3))],
    )
    if a.out:
        with open(a.out, "w") as f:
            json.dump(out, f, indent=2)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
