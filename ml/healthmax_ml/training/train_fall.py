"""Train and evaluate fall-like-event detectors.

    python -m healthmax_ml.training.train_fall [--epochs 40] [--cpu]

Data (first available): UP-Fall (real, waist IMU) -> MobiAct (real) -> synthetic (demonstration only).
Detectors compared: transparent rules, gradient boosting on phase features (traditional ML baseline),
and a lightweight 1-D CNN on the raw 6 s window. Subject-disjoint train / validation / test split; model
choices use validation only, results are reported on the held-out test subjects:

* window level  - precision, recall (sensitivity), specificity, F1, per-activity alarm rates;
* stream level  - every full test recording is scanned exactly like the API does: event sensitivity
                  (fall trials with a detection during the fall) and false alarms per hour of daily activity.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import f1_score

from healthmax_ml.constants import FALL_SAMPLE_RATE_HZ, FALL_WINDOW_SECONDS
from healthmax_ml.datasets import mobiact, synthetic_falls, upfall
from healthmax_ml.evaluation.metrics import binary_metrics
from healthmax_ml.feature_engineering.fall_features import FEATURE_NAMES, feature_matrix, feature_vector
from healthmax_ml.inference.fall import scan
from healthmax_ml.inference.fall_rules import RuleThresholds, evaluate
from healthmax_ml.models.registry import new_version, write_version
from healthmax_ml.training import tracking
from healthmax_ml.training.splits import (
    assert_disjoint,
    dataset_version,
    subject_split,
    synthetic_dataset_version,
)

ARTIFACTS = Path(__file__).resolve().parents[2] / "models" / "artifacts"
SEED = 7
THRESHOLD = 0.5  # fixed a priori for both classifiers; never tuned on test data


def per_kind(kinds: list[str], pred: np.ndarray) -> dict[str, float]:
    acc: dict[str, list[int]] = defaultdict(list)
    for k, p in zip(kinds, pred, strict=True):
        acc[k].append(int(p))
    return {k: round(float(np.mean(v)), 3) for k, v in sorted(acc.items())}


def stream_eval(recs: list[upfall.Recording], score: Callable[[np.ndarray], float]) -> dict[str, Any]:
    detected = falls = 0
    false_alarms = 0
    adl_seconds = 0.0
    by_activity: dict[str, int] = defaultdict(int)
    for r in recs:
        hits = scan(r.signal, score, THRESHOLD)
        if r.fall:
            falls += 1
            span = r.fall_span_s()
            ok = span is not None and any(span[0] - 1.0 <= t <= span[1] + 2.0 for t, _ in hits)
            detected += int(ok)
            if span is not None:
                extra = [t for t, _ in hits if not (span[0] - 1.0 <= t <= span[1] + 2.0)]
                false_alarms += len(extra)
                by_activity[upfall.ACTIVITIES[r.activity] + " (outside the fall)"] += len(extra)
        else:
            adl_seconds += r.duration_s
            false_alarms += len(hits)
            by_activity[upfall.ACTIVITIES[r.activity]] += len(hits)
    hours = adl_seconds / 3600
    return {
        "fall_trials": falls,
        "falls_detected": detected,
        "event_sensitivity": round(detected / falls, 4) if falls else None,
        "false_alarms": false_alarms,
        "daily_activity_hours_monitored": round(hours, 3),
        "false_alarms_per_hour": round(false_alarms / hours, 2) if hours else None,
        "false_alarms_by_activity": dict(sorted(by_activity.items())),
        "note": "Detection counted when a fall-like candidate peaks between 1 s before and 2 s after the tagged "
        "fall segment. False alarms: detections during daily-activity recordings, or outside the fall in fall "
        "recordings. Rate is per hour of scripted daily-activity recording (short trials; wide uncertainty).",
    }


def load_data() -> tuple[
    dict[str, Any], np.ndarray, np.ndarray, np.ndarray, list[str], list[upfall.Recording], str | None
]:
    if upfall.available():
        recs = upfall.load_recordings()
        X, y, groups, kinds = upfall.windows(recs)
        ds = {
            "name": "UP-Fall Detection Dataset (Martinez-Villasenor et al., 2019), waist IMU",
            "synthetic": False,
            "terms": "Public; citation required; no explicit data licence - used locally, not redistributed.",
        }
        return ds, X, y, groups, kinds, recs, dataset_version(upfall.default_root() / "manifest.json")
    if mobiact.available():
        X, y, groups, kinds = mobiact.load_fall_windows()
        return {"name": "MobiAct v2 (Vavoulas et al., 2016)", "synthetic": False}, X, y, groups, kinds, [], None
    generator = "healthmax_ml.datasets.synthetic_falls.generate"
    params = {"n_participants": 60, "per_kind": 6, "seed": SEED}
    s = synthetic_falls.generate(**params)
    ds = {
        "name": "HealthMax synthetic fall/ADL signals",
        "synthetic": True,
        "warning": "SYNTHETIC DEMONSTRATION DATA. Metrics describe generated signals only.",
        "generator": generator,
        "generator_params": params,
    }
    version = synthetic_dataset_version(generator, params, s.X, s.y, s.groups, s.kinds)  # P7-16
    return ds, s.X, s.y, s.groups, s.kinds, [], version


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--cpu", action="store_true")
    args = ap.parse_args(argv)

    dataset, X, y, groups, kinds, recs, data_version = load_data()
    n_subjects = len(set(groups.tolist()))
    split = subject_split(groups, n_val=max(2, n_subjects // 6), n_test=max(3, n_subjects // 4), seed=SEED)
    tr, va, te = split.masks(groups)
    assert_disjoint(train=groups[tr], val=groups[va], test=groups[te])
    print(
        f"Dataset: {dataset['name']} windows={len(y)} falls={int(y.sum())} subjects={n_subjects} "
        f"split train/val/test={len(split.train)}/{len(split.val)}/{len(split.test)}"
    )
    F = feature_matrix(X)
    kinds_te = [k for k, m in zip(kinds, te, strict=True) if m]
    test_recs = [r for r in recs if r.subject in set(split.test)]

    version = new_version()
    out = ARTIFACTS / "fall" / version
    out.mkdir(parents=True)
    params = {
        "seed": SEED,
        "dataset": dataset["name"],
        "dataset_version": data_version,
        "version": version,
        "threshold": THRESHOLD,
        "epochs": args.epochs,
        "test_subjects": list(split.test),
    }
    models: dict[str, dict[str, Any]] = {}
    with tracking.run("fall_detection", f"fall-{version}", params) as mlrun:
        thr = RuleThresholds()

        def rules_score(w: np.ndarray) -> float:
            return 1.0 if evaluate(w, FALL_SAMPLE_RATE_HZ, thr).fall_like else 0.0

        rule_pred = np.array([rules_score(w) for w in X[te]], dtype=int)
        rule_val = np.array([rules_score(w) for w in X[va]], dtype=int)
        models["rules"] = {
            "kind": "rules",
            "file": None,
            "algorithm": "Threshold rules: impact + 2 of free fall/stillness/posture",
            "validation_f1": round(float(f1_score(y[va], rule_val)), 4),
            "train_seconds": 0.0,
            "test": {**binary_metrics(y[te], rule_pred), "alarm_rate_by_activity": per_kind(kinds_te, rule_pred)},
        }

        # Traditional ML baseline: gradient boosting on phase features (small grid chosen on validation).
        t0 = time.time()
        grid = [(lr, leaves) for lr in (0.05, 0.1) for leaves in (15, 31)]
        cw = len(y[tr]) / (2 * max(1, int(y[tr].sum())))
        weights = np.where(y[tr] == 1, cw, 1.0)
        best_hgb, best_f1, best_cfg = None, -1.0, None
        for lr, leaves in grid:
            m = HistGradientBoostingClassifier(
                learning_rate=lr, max_leaf_nodes=leaves, max_iter=300, random_state=SEED
            ).fit(F[tr], y[tr], sample_weight=weights)
            f1 = float(f1_score(y[va], (m.predict_proba(F[va])[:, 1] >= THRESHOLD).astype(int)))
            if f1 > best_f1:
                best_hgb, best_f1, best_cfg = m, f1, {"learning_rate": lr, "max_leaf_nodes": leaves}
        assert best_hgb is not None
        joblib.dump(best_hgb, out / "fall_hgb.joblib", compress=3)
        hgb_pred = (best_hgb.predict_proba(F[te])[:, 1] >= THRESHOLD).astype(int)
        models["hgb"] = {
            "kind": "scikit-learn",
            "file": "fall_hgb.joblib",
            "algorithm": "HistGradientBoosting on 10 phase features",
            "hyperparameters": best_cfg,
            "validation_f1": round(best_f1, 4),
            "train_seconds": round(time.time() - t0, 1),
            "test": {**binary_metrics(y[te], hgb_pred), "alarm_rate_by_activity": per_kind(kinds_te, hgb_pred)},
        }

        # Lightweight deep learning model.
        from healthmax_ml.training.cnn import FallCNN
        from healthmax_ml.training.nn import device_info, export_onnx, predict_proba, train_classifier

        cnn, info = train_classifier(
            lambda mu, sd: FallCNN(mu, sd),
            X[tr],
            y[tr],
            X[va],
            y[va],
            args.epochs,
            SEED,
            out,
            class_weights=np.array([1.0, cw]),
            force_cpu=args.cpu,
        )
        cnn_prob = predict_proba(cnn, X[te])[:, 1]
        cnn_pred = (cnn_prob >= THRESHOLD).astype(int)
        diff = export_onnx(cnn, X[te][:64], out / "fall_cnn.onnx")
        val_f1 = float(f1_score(y[va], (predict_proba(cnn, X[va])[:, 1] >= THRESHOLD).astype(int)))
        models["cnn"] = {
            "kind": "onnx",
            "file": "fall_cnn.onnx",
            "algorithm": "Lightweight 1-D CNN on the raw 6 s window",
            "validation_f1": round(val_f1, 4),
            "train_seconds": info["train_seconds"],
            "onnx_parity_max_abs_diff": diff,
            "training": {k: v for k, v in info.items() if k != "history"},
            "test": {**binary_metrics(y[te], cnn_pred), "alarm_rate_by_activity": per_kind(kinds_te, cnn_pred)},
        }

        # Stream-level evaluation on full test recordings (same scanning code as the API).
        if test_recs:
            import onnxruntime as ort

            sess = ort.InferenceSession(str(out / "fall_cnn.onnx"), providers=["CPUExecutionProvider"])

            def cnn_score(w: np.ndarray) -> float:
                logits = sess.run(None, {"signals": w[None].astype(np.float32)})[0][0]
                e = np.exp(logits - logits.max())
                return float(e[1] / e.sum())

            scorers: dict[str, Callable[[np.ndarray], float]] = {
                "rules": rules_score,
                "hgb": lambda w: float(best_hgb.predict_proba(feature_vector(w)[None])[0, 1]),
                "cnn": cnn_score,
            }
            for key, fn in scorers.items():
                models[key]["stream"] = stream_eval(test_recs, fn)
                print(
                    f"  stream {key}: {models[key]['stream']['falls_detected']}/{models[key]['stream']['fall_trials']} "
                    f"falls, {models[key]['stream']['false_alarms_per_hour']} false alarms/hour"
                )

        for key, m in models.items():
            tracking.log_metrics(f"test.{key}", {k: v for k, v in m["test"].items() if not isinstance(v, dict)})
            if "stream" in m:
                tracking.log_metrics(
                    f"stream.{key}",
                    {k: v for k, v in m["stream"].items() if isinstance(v, (int, float)) and v is not None},
                )
            print(f"{key:6s} val F1 {m['validation_f1']:.3f} | test {m['test']}")
        served = max(("hgb", "cnn"), key=lambda k: models[k]["validation_f1"])
        print(f"Served classifier (best validation F1): {served}")

        # Demo windows are SYNTHETIC (UP-Fall/MobiAct signals are not redistributed).
        demo_set = synthetic_falls.generate(n_participants=2, per_kind=1, seed=99)
        demos, seen = [], set()
        for x, k, lab in zip(demo_set.X, demo_set.kinds, demo_set.y, strict=True):
            if k in seen:
                continue
            seen.add(k)
            demos.append(
                {
                    "id": f"synthetic-{k}",
                    "title": k.replace("_", " ").capitalize(),
                    "expected_fall_like": bool(lab),
                    "synthetic": True,
                    "source": "HealthMax synthetic fall/ADL signals (demonstration only)",
                    "sample_rate_hz": FALL_SAMPLE_RATE_HZ,
                    "acc_unit": "g",
                    "acc": np.round(x[:, :3], 4).tolist(),
                    "gyro": np.round(x[:, 3:6], 4).tolist(),
                }
            )
        (out / "demo_recordings.json").write_text(json.dumps(demos))

        import sklearn

        meta = {
            "task": "fall_like_event_detection",
            "dataset": {**dataset, "dataset_version": data_version},
            "served_classifier": served,
            "selection": "classifier with the higher validation F1 at the fixed 0.5 threshold",
            "window_seconds": FALL_WINDOW_SECONDS,
            "sample_rate_hz": FALL_SAMPLE_RATE_HZ,
            "feature_names": list(FEATURE_NAMES),
            "rule_thresholds": asdict(thr),
            "threshold": THRESHOLD,
            "split": {
                "type": "subject-disjoint (asserted)",
                "train_subjects": list(split.train),
                "validation_subjects": list(split.val),
                "test_subjects": list(split.test),
                "n_train": int(tr.sum()),
                "n_validation": int(va.sum()),
                "n_test": int(te.sum()),
                "test_recordings": len(test_recs),
            },
            "models": models,
            "environment": {"python": platform.python_version(), "scikit_learn": sklearn.__version__, **device_info()},
            "mlflow_run_id": mlrun.info.run_id,
            "limitations": [
                "Detects fall-LIKE movement patterns; every event requires human review.",
                (
                    "UP-Fall: 17 young healthy adults performing scripted falls onto mattresses in a lab - not older "
                    "adults, not real-world falls."
                    if "UP-Fall" in dataset["name"]
                    else f"Trained on {dataset['name']}; see the dataset notes for its population and conditions."
                ),
                "Only a waist/belt-worn sensor was used; other wear positions (wrist, pocket) are not supported.",
                "Falls without a hard impact (slow collapse, sliding from a chair) are unlikely to be detected.",
                "Not validated in real-world or clinical settings; must not be relied on for safety.",
            ],
        }
        write_version(ARTIFACTS, "fall", version, meta)
        import mlflow

        mlflow.log_artifacts(str(out))
        print(f"Saved artifacts to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
