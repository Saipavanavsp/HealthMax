# ruff: noqa: SIM115  (load-test tooling: non-cryptographic randomness, short-lived file reads)
"""Summarise Locust CSVs and resource samples from the Phase 7 load runs into one table (markdown)."""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from pathlib import Path


def main(results: str = "app/security/results", levels: tuple[int, ...] = (5, 10, 25, 50)) -> int:
    root = Path(results)
    print(
        "| Users | Requests | Throughput (req/s) | Failures | Throttled (429, by design) | p50 ms | p95 ms | p99 ms "
        "| Max ms |"
    )
    print("| --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    per_endpoint: dict[str, dict[int, tuple[str, str, str]]] = defaultdict(dict)
    resources: dict[int, dict[str, str]] = {}
    for u in levels:
        rows = list(csv.DictReader(open(root / f"load-u{u}_stats.csv")))
        agg = next(r for r in rows if r["Name"] == "Aggregated")
        thr_file = root / f"load-u{u}-throttled.json"
        thr = sum(json.load(open(thr_file)).values()) if thr_file.exists() else 0
        print(
            f"| {u} | {agg['Request Count']} | {float(agg['Requests/s']):.1f} | {agg['Failure Count']} | {thr} | "
            f"{agg['50%']} | {agg['95%']} | {agg['99%']} | {float(agg['Max Response Time']):.0f} |"
        )
        for r in rows:
            if r["Name"] != "Aggregated":
                per_endpoint[r["Name"]][u] = (r["50%"], r["95%"], r["99%"])
        cpu: dict[str, float] = defaultdict(float)
        mem: dict[str, float] = defaultdict(float)
        pg = rc = rm = gpu = gmem = 0.0
        for s in csv.DictReader(open(root / f"load-u{u}-resources.csv", encoding="utf-8-sig")):
            name = s["container"].replace("healthmax-", "").rsplit("-", 1)[0]
            try:
                cpu[name] = max(cpu[name], float(s["cpu_pct"]))
                mem[name] = max(mem[name], float(s["mem_mib"]))
                pg = max(pg, float(s["pg_connections"] or 0))
                rc = max(rc, float(s["redis_clients"] or 0))
                rm = max(rm, float(s["redis_used_mib"] or 0))
                gpu = max(gpu, float(s["gpu_util_pct"] or 0))
                gmem = max(gmem, float(s["gpu_mem_mib"] or 0))
            except ValueError:
                continue
        resources[u] = {
            "backend CPU % (peak)": f"{cpu.get('backend', 0):.0f}",
            "backend memory MiB (peak)": f"{mem.get('backend', 0):.0f}",
            "frontend CPU % (peak)": f"{cpu.get('frontend', 0):.0f}",
            "db CPU % (peak)": f"{cpu.get('db', 0):.0f}",
            "db memory MiB (peak)": f"{mem.get('db', 0):.0f}",
            "PostgreSQL connections (peak)": f"{pg:.0f}",
            "Redis clients (peak)": f"{rc:.0f}",
            "Redis memory MiB (peak)": f"{rm:.1f}",
            "GPU utilisation % (peak)": f"{gpu:.0f}",
            "GPU memory MiB (peak)": f"{gmem:.0f}",
        }
    print("\nPer endpoint: p50 / p95 / p99 ms\n")
    print("| Endpoint | " + " | ".join(f"{u} users" for u in levels) + " |")
    print("| --- |" + " --- |" * len(levels))
    for name, by in sorted(per_endpoint.items()):
        print(f"| {name} | " + " | ".join("/".join(by[u]) if u in by else "-" for u in levels) + " |")
    print("\nResources (sampled every 5 s)\n")
    print("| Metric | " + " | ".join(f"{u} users" for u in levels) + " |")
    print("| --- |" + " --- |" * len(levels))
    for k in resources[levels[0]]:
        print(f"| {k} | " + " | ".join(resources[u][k] for u in levels) + " |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1] if len(sys.argv) > 1 else "app/security/results"))
