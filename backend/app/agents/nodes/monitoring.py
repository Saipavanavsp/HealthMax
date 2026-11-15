"""Health Monitoring agent: authorised measurements, trends, threshold crossings, provenance and missing data.

Deterministic: every statement is built from the service output by a template, with the period, the number of
readings, where they came from (device / entered / simulated / model estimate) and the days without data. It
reads thresholds but cannot change them.
"""

from __future__ import annotations

from typing import Any

from app.agents.nodes.common import AgentTools, fmt
from app.agents.state import AgentState
from app.agents.tools.monitoring import PROVENANCE


def metric_text(m: dict[str, Any], period: dict[str, Any]) -> str:
    unit = f" {m['unit']}" if m["unit"] else ""
    text = (
        f"{m['label']}: average {fmt(m['mean'])}{unit} from {m['count']} readings on {m['days_with_data']} of "
        f"{period['days']} days ({period['start']} to {period['end']}); lowest {fmt(m['min'])}, "
        f"highest {fmt(m['max'])}."
    )
    if m["above_high"]:
        text += f" {m['above_high']} above the upper threshold of {fmt(m['threshold_high'])}{unit}."
    if m["below_low"]:
        text += f" {m['below_low']} below the lower threshold of {fmt(m['threshold_low'])}{unit}."
    if m["change_percent"] is not None:
        text += f" The average changed by {m['change_percent']:+.1f}% compared with the previous {period['days']} days."
    if m["includes_simulated"]:
        text += " Includes simulated data."
    if m.get("includes_estimates"):
        text += " Includes model estimates, which are not measurements."
    return text


def provenance_text(counts: dict[str, int]) -> str:
    return ", ".join(f"{n} {PROVENANCE.get(k, k)}" for k, n in sorted(counts.items()) if n)


def monitoring_agent(state: AgentState, t: AgentTools) -> dict[str, Any]:
    days = int((state.get("plan") or {}).get("period_days") or 30)
    data = t.call("get_health_trends", {"days": days})
    period, metrics = data["period"], data["metrics"]
    facts: list[dict[str, Any]] = []
    for i, m in enumerate(metrics, 1):
        facts.append(
            {
                "ref": f"M{i}",
                "kind": "measurement_summary",
                "metric": m["metric"],
                "text": metric_text(m, period),
                "period_start": period["start"],
                "period_end": period["end"],
                "latest_at": (m["latest"] or {}).get("measured_at"),
                "includes_simulated": m["includes_simulated"],
                "provenance": provenance_text(m["source_counts"]),
                "missing_days": m["missing_days"],
            }
        )
    missing: list[str] = []
    gaps = [m for m in metrics if m["missing_days"]]
    if gaps:
        missing.append(
            "Days without readings in this period: "
            + "; ".join(f"{m['label']} {m['missing_days']} of {period['days']}" for m in gaps)
            + "."
        )
    if data["metrics_without_readings"]:
        missing.append(
            "No readings in this period for: "
            + ", ".join(x.replace("_", " ") for x in data["metrics_without_readings"])
            + "."
        )
    totals: dict[str, int] = {}
    for m in metrics:
        for k, n in m["source_counts"].items():
            totals[k] = totals.get(k, 0) + n
    if not metrics:
        return {
            "status": "insufficient_evidence",
            "reason": f"No measurements were recorded in the last {days} days.",
            "period": period,
            "metrics": [],
            "facts": [],
            "missing_information": missing,
            "source_counts": {},
            "_trace": {"metrics": 0},
        }
    return {
        "status": "ok",
        "period": period,
        "facts": facts,
        "missing_information": missing,
        "metrics": [
            {
                k: m[k]
                for k in (
                    "metric",
                    "label",
                    "unit",
                    "mean",
                    "min",
                    "max",
                    "count",
                    "days_with_data",
                    "missing_days",
                    "above_high",
                    "below_low",
                    "threshold_low",
                    "threshold_high",
                    "change_percent",
                    "includes_simulated",
                    "includes_estimates",
                )
            }
            for m in metrics
        ],
        "source_counts": totals,
        "includes_simulated": any(m["includes_simulated"] for m in metrics),
        "includes_estimates": any(m["includes_estimates"] for m in metrics),
        "_trace": {"metrics": len(metrics), "metrics_without_readings": len(data["metrics_without_readings"])},
    }
