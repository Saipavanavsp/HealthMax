"""Model provenance for agent outputs: version, training data, evaluation and limitations.

Real and synthetic evaluations are kept strictly apart: each model's evaluation is reported under the
``data_kind`` of the dataset *that artifact* was evaluated on ("public_research_dataset" or "synthetic"), and a
synthetic evaluation is never presented as, combined with, or averaged into a real-world figure. No artifact here
has real-world (clinical or free-living) validation, and the output says so explicitly.
"""

from __future__ import annotations

from typing import Any

from healthmax_ml.models.registry import ArtifactError

from app.ml import runtime

REAL_WORLD = "not performed"  # no model in this deployment has clinical or free-living validation


def _data_kind(synthetic: bool) -> str:
    return "synthetic" if synthetic else "public_research_dataset"


def provenance(model_id: str) -> dict[str, Any]:
    try:
        meta = runtime.store().metadata(model_id)
    except ArtifactError as exc:
        return {"model": model_id, "available": False, "reason": str(exc)[:200]}
    if model_id == "har":
        return _har(meta)
    if model_id == "fall":
        return _fall(meta)
    return _anomaly(meta)


def _har(meta: dict[str, Any]) -> dict[str, Any]:
    served = meta.get("primary_model")
    spec = meta.get("models", {}).get(served, {})
    test = spec.get("test", {})
    data = meta.get("data", {})
    return {
        "model": "har",
        "available": True,
        "task": "activity recognition",
        "version": meta.get("version"),
        "variant": served,
        "algorithm": spec.get("algorithm"),
        "training_data": {
            "dataset": data.get("dataset"),
            "dataset_version": data.get("dataset_version"),
            "data_kind": _data_kind(False),
        },
        "evaluation": {
            "data_kind": _data_kind(False),
            "description": f"Held-out participants of {data.get('dataset')} (not used for training or selection)",
            "test_participants": len(data.get("test_subjects", [])),
            "accuracy": test.get("accuracy"),
            "macro_f1": test.get("macro_f1"),
        },
        "real_world_validation": REAL_WORLD,
        "limitations": list(meta.get("limitations", [])),
    }


def _fall(meta: dict[str, Any]) -> dict[str, Any]:
    ds = meta.get("dataset", {})
    synthetic = bool(ds.get("synthetic", True))  # unknown provenance is treated as synthetic, never as real
    served = meta.get("served_classifier")
    spec = meta.get("models", {}).get(served, {})
    test = spec.get("test", {})
    evaluation: dict[str, Any] = {
        "data_kind": _data_kind(synthetic),
        "description": (
            "Generated (synthetic) signals only" if synthetic else f"Held-out participants of {ds.get('name')}"
        ),
        "window_sensitivity": test.get("recall_sensitivity"),
        "window_specificity": test.get("specificity"),
    }
    if synthetic:
        evaluation["warning"] = (
            "These figures describe synthetic demonstration signals. They are not evidence of real-world fall "
            "detection accuracy, which is unknown."
        )
    elif spec.get("stream"):
        evaluation["false_alarms_per_hour"] = spec["stream"].get("false_alarms_per_hour")
        evaluation["events_detected"] = f"{spec['stream'].get('falls_detected')} of {spec['stream'].get('fall_trials')}"
    return {
        "model": "fall",
        "available": True,
        "task": "fall-like event detection (every event requires human review)",
        "version": meta.get("version"),
        "variant": f"rules+{served}" if served else "rules",
        "algorithm": spec.get("algorithm"),
        "synthetic_training_data": synthetic,
        "training_data": {
            "dataset": ds.get("name"),
            "dataset_version": ds.get("dataset_version"),
            "data_kind": _data_kind(synthetic),
        },
        "evaluation": evaluation,
        "real_world_validation": REAL_WORLD,
        "limitations": list(meta.get("limitations", [])),
    }


def _anomaly(meta: dict[str, Any]) -> dict[str, Any]:
    ds = meta.get("dataset", {})
    synthetic = bool(ds.get("synthetic", True))
    ens = meta.get("results", {}).get("ensemble", {})
    return {
        "model": "anomaly",
        "available": True,
        "task": "unusual-change detection against the patient's own baseline",
        "version": meta.get("version"),
        "variant": "robust_z+isolation_forest+autoencoder (fitted per patient at analysis time)",
        "training_data": {"dataset": "the patient's own earlier measurements", "data_kind": "patient_baseline"},
        "evaluation": {
            "data_kind": _data_kind(synthetic),
            "description": ds.get("name"),
            "episode_day_recall": ens.get("day_recall"),
            "false_alarm_rate_per_normal_day": ens.get("false_alarm_rate_per_normal_day"),
            **({"warning": ds.get("warning")} if synthetic else {}),
        },
        "real_world_validation": REAL_WORLD,
        "limitations": list(meta.get("limitations", [])),
    }
