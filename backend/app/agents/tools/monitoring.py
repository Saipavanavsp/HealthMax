"""Monitoring tools: Phase 2 measurement services, as the requesting user, for the workflow's patient only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import Field

from app.agents.tools.common import Args, CallContext, ToolSpec, num, session

PROVENANCE = {
    "device": "measured by a device",
    "manual": "entered by a person",
    "simulated": "simulated demonstration data",
    "model_estimate": "model estimate (not a measurement)",
}


class TrendArgs(Args):
    days: int = Field(default=30, ge=1, le=366)
    metrics: list[str] | None = Field(default=None, max_length=12)


class MeasurementArgs(Args):
    metric: str = Field(max_length=40)
    days: int = Field(default=7, ge=1, le=366)
    limit: int = Field(default=10, ge=1, le=50)


class LimitArgs(Args):
    limit: int = Field(default=10, ge=1, le=50)


class NoArgs(Args):
    pass


def get_health_trends(cc: CallContext, days: int = 30, metrics: list[str] | None = None) -> dict[str, Any]:
    """Per-metric summary for the last ``days`` local days (patient's time zone) and the period before it, with
    readings outside thresholds, provenance counts and missing days. Metrics without readings are listed."""
    from app.models.health import MetricType
    from app.services import measurement_service

    pid = cc.require_patient("get_health_trends")
    wanted = [MetricType(m) for m in metrics] if metrics else list(MetricType)
    out: list[dict[str, Any]] = []
    missing_metrics: list[str] = []
    period: dict[str, Any] = {}
    with session(cc) as (db, user):
        for mt in wanted:
            t = measurement_service.trend(db, user, pid, mt, days, cc.ctx)
            period = {
                "start": t.period_start.isoformat(),
                "end": t.period_end.isoformat(),
                "days": days,
                "timezone": t.timezone,
            }
            if t.summary.count == 0:
                missing_metrics.append(mt.value)
                continue
            sources = {k: v for k, v in t.source_counts.items() if v}
            out.append(
                {
                    "metric": mt.value,
                    "label": t.metric.label,
                    "unit": t.metric.unit,
                    "count": t.summary.count,
                    "days_with_data": t.summary.days_with_data,
                    "missing_days": max(0, days - t.summary.days_with_data),
                    "mean": num(t.summary.mean),
                    "min": num(t.summary.min),
                    "max": num(t.summary.max),
                    "previous_period_mean": num(t.previous_period_mean),
                    "change_percent": num(t.change_percent),
                    "latest": None
                    if t.latest is None
                    else {
                        "value": num(t.latest.value),
                        "measured_at": t.latest.measured_at.isoformat(),
                        "source": t.latest.source.value,
                    },
                    "threshold_low": t.thresholds.low,
                    "threshold_high": t.thresholds.high,
                    "below_low": t.readings_below_low,
                    "above_high": t.readings_above_high,
                    "source_counts": sources,
                    "includes_simulated": t.includes_simulated,
                    "includes_estimates": bool(sources.get("model_estimate")),
                    "patient_id": str(t.patient_id),
                }
            )
    return {"period": period, "metrics": out, "metrics_without_readings": missing_metrics, "patient_id": str(pid)}


def get_patient_measurements(cc: CallContext, metric: str, days: int = 7, limit: int = 10) -> dict[str, Any]:
    """The most recent readings of one metric, each with its provenance (source)."""
    from app.models.health import MetricType
    from app.schemas.common import PageParams
    from app.services import measurement_service

    pid = cc.require_patient("get_patient_measurements")
    with session(cc) as (db, user):
        items, total = measurement_service.list_measurements(
            db,
            user,
            pid,
            PageParams(page=1, page_size=limit),
            MetricType(metric),
            None,
            datetime.now(UTC) - timedelta(days=days),
            None,
            cc.ctx,
        )
        return {
            "metric": metric,
            "total": total,
            "patient_id": str(pid),
            "readings": [
                {
                    "value": num(m.value),
                    "unit": m.unit,
                    "measured_at": m.measured_at.isoformat(),
                    "source": m.source.value,
                }
                for m in items
            ],
        }


def get_anomaly_history(cc: CallContext, limit: int = 10) -> dict[str, Any]:
    from app.schemas.common import PageParams
    from app.services import anomaly_service

    pid = cc.require_patient("get_anomaly_history")
    with session(cc) as (db, user):
        items, total = anomaly_service.history(db, user, pid, PageParams(page=1, page_size=limit))
        return {
            "total": total,
            "patient_id": str(pid),
            "runs": [
                {
                    "id": str(r.id),
                    "created_at": r.created_at.isoformat(),
                    "flagged_days": r.flagged_days,
                    "analysis_start": r.analysis_start.isoformat() if r.analysis_start else None,
                    "analysis_end": r.analysis_end.isoformat() if r.analysis_end else None,
                    "includes_simulated": r.includes_simulated,
                }
                for r in items
            ],
        }


def get_threshold_configuration(cc: CallContext) -> dict[str, Any]:
    """The patient's highlight thresholds (read-only: no agent can change them)."""
    from app.services import measurement_service

    pid = cc.require_patient("get_threshold_configuration")
    with session(cc) as (db, user):
        return {
            "patient_id": str(pid),
            "thresholds": [
                {"metric": t.metric_type.value, "low": t.low, "high": t.high, "is_default": t.is_default}
                for t in measurement_service.list_thresholds(db, user, pid)
            ],
        }


MON = frozenset({"monitoring"})
SPECS = [
    ToolSpec(
        "get_health_trends",
        get_health_trends,
        TrendArgs,
        frozenset({"monitoring", "ml"}),
        lambda o: {
            "metrics_returned": len(o["metrics"]),
            "metrics_without_readings": len(o["metrics_without_readings"]),
        },
    ),
    ToolSpec(
        "get_patient_measurements",
        get_patient_measurements,
        MeasurementArgs,
        MON,
        lambda o: {"readings_returned": len(o["readings"])},
    ),
    ToolSpec(
        "get_anomaly_history",
        get_anomaly_history,
        LimitArgs,
        frozenset({"monitoring", "ml"}),
        lambda o: {"runs_returned": len(o["runs"])},
    ),
    ToolSpec(
        "get_threshold_configuration",
        get_threshold_configuration,
        NoArgs,
        MON,
        lambda o: {"thresholds": len(o["thresholds"])},
    ),
]
