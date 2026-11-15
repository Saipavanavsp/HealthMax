"""Planted-episode evaluation of the anomaly pipeline, end to end through the Phase 2 data layer.

    python -m app.ml.evaluate_anomaly [--seeds 30]

For every evaluation seed:
  1. a fresh, isolated database and a consenting test patient are created;
  2. 60 days of SIMULATED data are generated with the production simulator service
     (`measurement_service.simulate`), which returns the documented 3-day episode
     (raised heart rate, temperature and respiratory rate);
  3. the production `anomaly_service.analyze` reads the stored measurements back from the database and
     analyses the last 14 complete days against the patient's own baseline;
  4. flagged days are compared with the documented episode days.

Seeds 1001-1030 are evaluation-only; development and unit tests use seeds 1-10. Thresholds are fixed
in code (|z| >= 3.5, validation-day maxima) and are not tuned on these results.
Results describe SIMULATED data only - not clinical or real-world performance.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

EVAL_SEEDS_START = 1001
# Each method's own decision, scored independently on the same run, plus the combined decision the product uses
# (a day is unusual if the robust z-score flags it or two methods agree). "robust_z" alone is also exactly what
# runs without AI consent.
CONFIGS = ("robust_z", "isolation_forest", "autoencoder", "ensemble")
EPISODE_FEATURES = {"heart_rate_mean", "heart_rate_night", "body_temperature_mean", "respiratory_rate_mean"}


def _patient(db: Session, seed: int) -> Any:
    from app.core.security import hash_password
    from app.models.user import PatientProfile, Role, User

    u = User(
        email=f"eval-{seed}@example.invalid",
        hashed_password=hash_password("not-used-0123456789"),
        full_name="Evaluation patient (simulated)",
        role=Role.PATIENT,
    )
    u.patient_profile = PatientProfile(timezone="UTC", consent_ai_processing=True)
    db.add(u)
    db.commit()
    return u


def evaluate(seeds: int, start: int = EVAL_SEEDS_START) -> dict[str, Any]:
    from app.db.base import Base
    from app.db.session import build_engine
    from app.schemas.ml import AnomalyRequest
    from app.services import anomaly_service, measurement_service
    from app.services.context import RequestContext

    totals: dict[str, Counter[str]] = {k: Counter() for k in CONFIGS}
    contributing: Counter[str] = Counter()
    per_seed: list[dict[str, Any]] = []
    ctx = RequestContext(request_id="anomaly-evaluation")
    for seed in range(start, start + seeds):
        engine = build_engine("sqlite://")
        Base.metadata.create_all(engine)
        with Session(engine, expire_on_commit=False) as db:
            patient = _patient(db, seed)
            sim = measurement_service.simulate(db, patient, 60, seed, ctx)
            if sim.injected_episode_start is None or sim.injected_episode_end is None:
                raise RuntimeError("simulator did not document an episode")
            ep = {
                sim.injected_episode_start + timedelta(days=i)
                for i in range((sim.injected_episode_end - sim.injected_episode_start).days + 1)
            }
            row: dict[str, Any] = {"seed": seed, "episode": [d.isoformat() for d in sorted(ep)], "configs": {}}
            run = anomaly_service.analyze(db, patient, None, AnomalyRequest(analysis_days=14, baseline_days=42), ctx)
            analysed = {d.date for d in run.days}
            for name in CONFIGS:
                flagged = {d.date for d in run.days if (d.flagged if name == "ensemble" else name in d.methods_flagged)}
                t = totals[name]
                t["tp"] += len(flagged & ep)
                t["fn"] += len((ep & analysed) - flagged)
                t["fp"] += len(flagged - ep)
                t["tn"] += len(analysed - flagged - ep)
                t["episodes_detected"] += int(bool(flagged & ep))
                t["analysed_days"] += len(analysed)
                if name == "ensemble":
                    for d in run.days:
                        if d.flagged and d.date in ep:
                            contributing.update(x.feature for x in d.deviations)
                    row["daily_scores"] = [
                        {
                            "date": d.date.isoformat(),
                            "flagged": d.flagged,
                            "robust_z_max": d.robust_z_max,
                            "isolation_forest": d.if_score,
                            "autoencoder": d.ae_error,
                            "episode": d.date in ep,
                        }
                        for d in run.days
                    ]
                row["configs"][name] = sorted(x.isoformat() for x in flagged)
            row["methods_run"] = run.methods_run
            per_seed.append(row)
        engine.dispose()

    results: dict[str, Any] = {}
    for name, t in totals.items():
        prec = t["tp"] / (t["tp"] + t["fp"]) if t["tp"] + t["fp"] else 0.0
        rec = t["tp"] / (t["tp"] + t["fn"]) if t["tp"] + t["fn"] else 0.0
        normal = t["fp"] + t["tn"]
        results[name] = {
            **dict(t),
            "day_precision": round(prec, 4),
            "day_recall": round(rec, 4),
            "day_f1": round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
            "false_alarm_rate_per_normal_day": round(t["fp"] / normal, 4) if normal else 0.0,
            "false_alarms_per_30_normal_days": round(30 * t["fp"] / normal, 2) if normal else 0.0,
            "episode_detection_rate": round(t["episodes_detected"] / seeds, 4),
        }
    n_feat = sum(contributing.values()) or 1
    return {
        "name": "anomaly",
        "task": "personal_baseline_anomaly_detection",
        "dataset": {
            "name": "HealthMax simulator via the Phase 2 measurement service",
            "synthetic": True,
            "warning": "Simulated data only; not evidence of clinical or real-world performance.",
        },
        "protocol": {
            "seeds": f"{start}-{start + seeds - 1} (evaluation only; development uses 1-10)",
            "days": 60,
            "analysis_days": 14,
            "baseline_days": 42,
            "today_excluded": True,
            "episode": "documented by measurement_service.simulate: 3 days of raised heart rate, temperature and "
            "respiratory rate",
            "thresholds": "fixed in code; not tuned on these results",
        },
        "results": results,
        "contributing_measurements_on_detected_episode_days": {
            k: round(v / n_feat, 3) for k, v in contributing.most_common()
        },
        "share_of_contributions_from_planted_measurements": round(
            sum(v for k, v in contributing.items() if k in EPISODE_FEATURES) / n_feat, 3
        ),
        "per_seed": per_seed,
        "generated_at": datetime.now(UTC).isoformat(),
    }


def markdown(report: dict[str, Any]) -> str:
    lines = [
        "# Anomaly detection: planted-episode evaluation (SIMULATED data)",
        "",
        f"Protocol: {report['protocol']['seeds']}; {report['protocol']['days']} days per patient; last "
        f"{report['protocol']['analysis_days']} complete days analysed against the previous "
        f"{report['protocol']['baseline_days']}.",
        "",
        "| Decision | Episode days found | Day precision | False alarms / normal day | Per 30 normal days | "
        "Episodes detected |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for k, r in report["results"].items():
        lines.append(
            f"| {k} | {r['tp']}/{r['tp'] + r['fn']} ({r['day_recall']:.0%}) | {r['day_precision']:.2f} | "
            f"{r['false_alarm_rate_per_normal_day']:.1%} | {r['false_alarms_per_30_normal_days']} | "
            f"{r['episodes_detected']} |"
        )
    lines += ["", "Contributing measurements on detected episode days (share of listed deviations):", ""]
    lines += [f"- {k}: {v:.0%}" for k, v in report["contributing_measurements_on_detected_episode_days"].items()]
    lines += ["", report["dataset"]["warning"]]
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument(
        "--seed-start",
        type=int,
        default=EVAL_SEEDS_START,
        help="first seed (use an unused block, e.g. 2001, for a stability re-check)",
    )
    ap.add_argument(
        "--out", default=None, help="write the report to this directory only; do NOT register a new model version"
    )
    args = ap.parse_args()
    from healthmax_ml.models.registry import new_version, write_version

    from app.core.config import get_settings

    report = evaluate(args.seeds, args.seed_start)
    if args.out:
        out_dir = Path(args.out)
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "evaluation.json").write_text(json.dumps(report, indent=2, default=str))
        (out_dir / "report.md").write_text(markdown(report))
        print(markdown(report))
        print(f"Saved to {out_dir} (no model version registered)")
        return 0
    root = Path(get_settings().ml_model_dir)
    version = new_version()
    out = root / "anomaly" / version
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps(report, indent=2, default=str))
    (out / "report.md").write_text(markdown(report))
    summary = {k: v for k, v in report.items() if k not in ("per_seed",)}
    write_version(
        root,
        "anomaly",
        version,
        {
            **summary,
            "methods": {
                "robust_z": "rolling median/MAD over the trailing 42 days, |z| >= 3.5",
                "isolation_forest": "per patient; threshold = max score on held-out later baseline days",
                "autoencoder": "per-patient MLP; threshold = max reconstruction error on held-out days",
            },
            "limitations": [
                "Evaluated on simulated data with a simple, documented episode type.",
                "Expect occasional false alarms on normal days (see results); a flag is a prompt to look, "
                "not a diagnosis.",
                "Needs at least 14 baseline days; measurements with sparse history are skipped and reported.",
            ],
        },
    )
    print(markdown(report))
    print(f"Saved to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
