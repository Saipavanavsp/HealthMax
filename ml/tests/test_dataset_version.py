"""P7-16: the synthetic dataset version is deterministic and changes with the data or the generator parameters."""

import json
from pathlib import Path

from healthmax_ml.datasets import synthetic_falls
from healthmax_ml.training.splits import synthetic_dataset_version

GEN = "healthmax_ml.datasets.synthetic_falls.generate"


def _version(**params: int) -> str:
    s = synthetic_falls.generate(**params)
    return synthetic_dataset_version(GEN, params, s.X, s.y, s.groups, s.kinds)


def test_same_seed_same_version() -> None:
    assert _version(n_participants=4, per_kind=1, seed=3) == _version(n_participants=4, per_kind=1, seed=3)


def test_version_changes_with_seed_and_size() -> None:
    base = _version(n_participants=4, per_kind=1, seed=3)
    assert base.startswith("sha256:") and len(base) == len("sha256:") + 16
    assert _version(n_participants=4, per_kind=1, seed=4) != base
    assert _version(n_participants=5, per_kind=1, seed=3) != base


def test_served_fall_model_records_its_dataset_version() -> None:
    root = Path(__file__).resolve().parents[1] / "models" / "artifacts" / "fall"
    latest = sorted(p for p in root.iterdir() if p.is_dir())[-1]
    ds = json.loads((latest / "metadata.json").read_text())["dataset"]
    assert ds["dataset_version"], "P7-16: the training dataset version must be recorded"
    assert ds["synthetic"] is True and ds["generator_params"]["seed"] == 7
