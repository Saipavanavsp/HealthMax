"""Train and compare human-activity-recognition models on UCI HAR.

    python -m healthmax_ml.training.train_har [--epochs 40] [--cpu]

Models compared under one protocol (no participant in more than one set):
  * Random Forest baseline on hand-crafted features (fixed, conventional configuration)
  * Gradient-boosting / logistic feature model (hyper-parameters by 5-fold GroupKFold on training subjects)
  * 1-D CNN on raw signals
  * CNN-LSTM on raw signals (temporal model)
Every model is fitted on the training subjects, *selected* on 4 held-out validation subjects and *reported*
on the official 9 UCI test subjects. The test set never influences any choice.
"""

from __future__ import annotations

import argparse
import json
import platform
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.base import clone
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import f1_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from healthmax_ml.constants import ACTIVITY_LABELS, HAR_SAMPLE_RATE_HZ, HAR_STEP, HAR_WINDOW
from healthmax_ml.datasets import uci_har, wisdm
from healthmax_ml.datasets.download import RAW_DIR
from healthmax_ml.evaluation.metrics import classification_metrics, plot_confusion
from healthmax_ml.feature_engineering import har_features
from healthmax_ml.models.registry import new_version, write_version
from healthmax_ml.training import tracking
from healthmax_ml.training.splits import assert_disjoint, dataset_version, subject_split

ARTIFACTS = Path(__file__).resolve().parents[2] / "models" / "artifacts"
SEED = 42
LABELS = list(ACTIVITY_LABELS)


def random_forest() -> RandomForestClassifier:
    return RandomForestClassifier(n_estimators=200, min_samples_leaf=2, n_jobs=-1, random_state=SEED)


def feature_candidates() -> dict[str, Any]:
    return {
        "logreg": make_pipeline(StandardScaler(), LogisticRegression(max_iter=4000, C=1.0)),
        "hgb_lr0.1_leaf31": HistGradientBoostingClassifier(
            learning_rate=0.1, max_leaf_nodes=31, max_iter=300, early_stopping=False, random_state=SEED
        ),
        "hgb_lr0.05_leaf15": HistGradientBoostingClassifier(
            learning_rate=0.05, max_leaf_nodes=15, max_iter=400, early_stopping=False, random_state=SEED
        ),
    }


def macro_f1(y: np.ndarray, p: np.ndarray) -> float:
    return float(f1_score(y, p, average="macro"))


def select_feature_model(F: np.ndarray, y: np.ndarray, groups: np.ndarray) -> tuple[str, dict[str, float]]:
    scores: dict[str, float] = {}
    for name, est in feature_candidates().items():
        fold = [
            macro_f1(y[va], clone(est).fit(F[tr], y[tr]).predict(F[va]))
            for tr, va in GroupKFold(n_splits=5).split(F, y, groups)
        ]
        scores[name] = round(float(np.mean(fold)), 4)
        print(f"  CV {name:20s} macro-F1 {scores[name]:.4f}")
    return max(scores, key=lambda k: scores[k]), scores


def demo_recordings(test: uci_har.HARSplit) -> list[dict[str, object]]:
    """Real recordings from UCI HAR *test* subjects (never used for training). UCI HAR is CC BY 4.0."""
    recs = uci_har.continuous_recordings(test, max_seconds=12)
    out = []
    for subject in (2, 9):
        segs: dict[int, np.ndarray] = {}
        for r in recs:
            sig = np.asarray(r["signal"])
            lab = int(r["label"])  # type: ignore[call-overload]
            if r["subject"] == subject and lab not in segs and len(sig) >= 500:
                segs[lab] = sig[:500]
        parts, segments, t = [], [], 0.0
        for lab in range(6):
            if lab in segs:
                parts.append(segs[lab])
                dur = len(segs[lab]) / HAR_SAMPLE_RATE_HZ
                segments.append({"start_s": t, "end_s": t + dur, "label": LABELS[lab]})
                t += dur
        sig = np.concatenate(parts)
        out.append(
            {
                "id": f"uci-har-test-subject-{subject}",
                "title": f"UCI HAR test participant {subject}: six activities",
                "description": "Real smartphone recordings (waist-mounted, 50 Hz) from the public UCI HAR dataset "
                "(CC BY 4.0). 10-second segments of each activity were joined in sequence. This participant was "
                "never used for training.",
                "source": "UCI HAR public dataset (Anguita et al., 2013)",
                "sample_rate_hz": HAR_SAMPLE_RATE_HZ,
                "acc_unit": "g",
                "acc": np.round(sig[:, :3], 4).tolist(),
                "gyro": np.round(sig[:, 3:6], 4).tolist(),
                "segments": segments,
            }
        )
    return out


def wisdm_cross_check(train: uci_har.HARSplit, test: uci_har.HARSplit) -> dict[str, Any]:
    w = wisdm.load()
    hgb = feature_candidates()["hgb_lr0.1_leaf31"]
    acc_model = clone(hgb).fit(har_features.extract(train.X[:, :, :3], acc_only=True), train.y)
    Fw = har_features.extract(w.X, acc_only=True)
    within = [
        macro_f1(w.y[va], clone(hgb).fit(Fw[tr], w.y[tr]).predict(Fw[va]))
        for tr, va in GroupKFold(n_splits=5).split(Fw, w.y, w.subjects)
    ]
    manifest = RAW_DIR / "wisdm" / "manifest.json"
    return {
        "uci_test_acc_only": classification_metrics(
            test.y, acc_model.predict(har_features.extract(test.X[:, :, :3], acc_only=True)), LABELS
        ),
        "wisdm_trained_on_uci": classification_metrics(w.y, acc_model.predict(Fw), LABELS),
        "wisdm_within_dataset_groupkfold_macro_f1": round(float(np.mean(within)), 4),
        "wisdm_dataset_version": dataset_version(manifest) if manifest.exists() else None,
        "note": "WISDM: phone in trouser pocket (gravity on the y axis when upright), 20 Hz resampled to 50 Hz, "
        "no 'lying' class. UCI HAR: waist phone (gravity on x). The cross-dataset collapse reflects device "
        "orientation/placement, diagnosed from the mean acceleration vectors.",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--epochs", type=int, default=40)
    ap.add_argument("--cpu", action="store_true", help="force CPU training (CUDA is used when available)")
    args = ap.parse_args(argv)

    print("Loading UCI HAR...")
    train, test = uci_har.load_split("train"), uci_har.load_split("test")
    root = uci_har.default_root()
    manifest = json.loads((root / "manifest.json").read_text())
    data_version = dataset_version(root / "manifest.json")
    split = subject_split(train.subjects, n_val=4, n_test=0, seed=SEED, fixed_test=[])
    assert_disjoint(train=split.train, val=split.val, test=test.subjects)
    fit = np.isin(train.subjects, split.train)
    val = np.isin(train.subjects, split.val)
    print("Extracting features...")
    Ftr, Fte = har_features.extract(train.X), har_features.extract(test.X)

    version = new_version()
    out = ARTIFACTS / "har" / version
    out.mkdir(parents=True)
    params = {
        "seed": SEED,
        "window": HAR_WINDOW,
        "step": HAR_STEP,
        "fs": HAR_SAMPLE_RATE_HZ,
        "n_features": Ftr.shape[1],
        "epochs": args.epochs,
        "version": version,
        "dataset": "UCI HAR",
        "dataset_version": data_version,
        "validation_subjects": list(split.val),
    }
    models: dict[str, dict[str, Any]] = {}

    with tracking.run("har", f"har-{version}", params) as mlrun:
        t0 = time.time()
        rf = random_forest().fit(Ftr[fit], train.y[fit])
        models["random_forest"] = {
            "kind": "scikit-learn",
            "algorithm": "Random Forest (200 trees) on 171 features - baseline",
            "file": None,
            "train_seconds": round(time.time() - t0, 1),
            "validation_macro_f1": round(macro_f1(train.y[val], rf.predict(Ftr[val])), 4),
            "test": classification_metrics(test.y, rf.predict(Fte), LABELS),
        }

        print("Selecting feature model (5-fold GroupKFold on training subjects)...")
        best_name, cv_scores = select_feature_model(Ftr[fit], train.y[fit], train.subjects[fit])
        t0 = time.time()
        fm = clone(feature_candidates()[best_name]).fit(Ftr[fit], train.y[fit])
        joblib.dump(fm, out / "har_features.joblib", compress=3)
        models["feature_model"] = {
            "kind": "scikit-learn",
            "algorithm": best_name,
            "file": "har_features.joblib",
            "cv_macro_f1_by_candidate": cv_scores,
            "train_seconds": round(time.time() - t0, 1),
            "validation_macro_f1": round(macro_f1(train.y[val], fm.predict(Ftr[val])), 4),
            "test": classification_metrics(test.y, fm.predict(Fte), LABELS),
        }

        from healthmax_ml.training.cnn import HARCNN, HARCNNLSTM
        from healthmax_ml.training.nn import device_info, export_onnx, predict_proba, train_classifier

        nets: list[tuple[str, Any, str]] = [
            ("cnn", HARCNN, "1-D CNN (4 conv blocks, global average pooling)"),
            ("cnn_lstm", HARCNNLSTM, "CNN-LSTM (2 conv blocks + bidirectional LSTM)"),
        ]
        for key, cls, desc in nets:
            print(f"Training {key}...")
            net, info = train_classifier(
                lambda m, s, c=cls: c(m, s),
                train.X[fit],
                train.y[fit],
                train.X[val],
                train.y[val],
                args.epochs,
                SEED,
                out,
                force_cpu=args.cpu,
            )
            pred = predict_proba(net, test.X).argmax(1)
            diff = export_onnx(net, test.X[:256], out / f"har_{key}.onnx")
            models[key] = {
                "kind": "onnx",
                "algorithm": desc,
                "file": f"har_{key}.onnx",
                "validation_macro_f1": info["val_macro_f1"],
                "train_seconds": info["train_seconds"],
                "onnx_parity_max_abs_diff": diff,
                "training": {k: v for k, v in info.items() if k != "history"},
                "history": info["history"],
                "test": classification_metrics(test.y, pred, LABELS),
            }
            print(
                f"  {key}: val {info['val_macro_f1']} test F1 {models[key]['test']['macro_f1']} "
                f"({info['train_seconds']} s on {info['device']}), ONNX |diff| {diff:.1e}"
            )

        for key, m in models.items():
            plot_confusion(
                m["test"]["confusion_matrix"], LABELS, f"{key} - UCI HAR test subjects", out / f"confusion_{key}.png"
            )
            tracking.log_metrics(f"test.{key}", m["test"])
            tracking.log_metrics(
                f"val.{key}", {"macro_f1": m["validation_macro_f1"], "train_seconds": m["train_seconds"]}
            )
        servable = [k for k, m in models.items() if m["file"]]
        primary = max(servable, key=lambda k: models[k]["validation_macro_f1"])
        print("Comparison (validation -> test macro-F1):")
        for k, m in models.items():
            print(f"  {k:14s} {m['validation_macro_f1']:.4f} -> {m['test']['macro_f1']:.4f}")
        print(f"Served model (best validation macro-F1): {primary}")

        print("Cross-dataset check (accelerometer only) on WISDM...")
        try:
            cross = wisdm_cross_check(train, test)
            tracking.log_metrics("cross.wisdm_from_uci", cross["wisdm_trained_on_uci"])
        except FileNotFoundError as exc:
            cross = {"skipped": str(exc)}

        (out / "demo_recordings.json").write_text(json.dumps(demo_recordings(test)))
        import sklearn

        meta = {
            "task": "human_activity_recognition",
            "labels": LABELS,
            "primary_model": primary,
            "selection": "highest macro-F1 on the validation subjects; the test set is reported, never used to choose",
            "models": models,
            "cross_dataset": cross,
            "input": {
                "sample_rate_hz": HAR_SAMPLE_RATE_HZ,
                "window_samples": HAR_WINDOW,
                "step_samples": HAR_STEP,
                "channels": ["acc_x", "acc_y", "acc_z", "gyro_x", "gyro_y", "gyro_z"],
                "units": {"acc": "g (including gravity)", "gyro": "rad/s"},
                "placement": "smartphone worn at the waist (as in UCI HAR)",
                "feature_names": har_features.feature_names(),
            },
            "data": {
                "dataset": "UCI HAR (Anguita et al., 2013), CC BY 4.0",
                "source": manifest["source"],
                "dataset_version": data_version,
                "train_subjects": list(split.train),
                "validation_subjects": list(split.val),
                "test_subjects": sorted(set(test.subjects.tolist())),
                "n_train_windows": int(fit.sum()),
                "n_validation_windows": int(val.sum()),
                "n_test_windows": len(test.y),
                "split": "subject-disjoint (asserted)",
            },
            "environment": {
                "python": platform.python_version(),
                "scikit_learn": sklearn.__version__,
                "numpy": np.__version__,
                **device_info(),
            },
            "mlflow_run_id": mlrun.info.run_id,
            "limitations": [
                "Trained on 30 adults (19-48 years) performing scripted activities in a lab setting.",
                "Expects a waist-worn phone in the UCI HAR orientation; accuracy collapses for other placements "
                "(see the WISDM cross-dataset check).",
                "Transitions and activities outside the six classes are forced into one of the six labels.",
                "Not validated for clinical use or for people with mobility impairments.",
            ],
        }
        write_version(ARTIFACTS, "har", version, meta)
        import mlflow

        mlflow.log_artifacts(str(out))
        print(f"Saved artifacts to {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
