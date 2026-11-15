"""MLflow tracking helpers. Runs are stored locally in ml/mlruns (SQLite backend + file artifacts).

Browse with:  docker compose --profile ml run --rm -p 5000:5000 ml \
                mlflow ui --backend-store-uri sqlite:///mlruns/mlflow.db --host 0.0.0.0
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

ML_ROOT = Path(__file__).resolve().parents[2]
MLRUNS = ML_ROOT / "mlruns"


@contextmanager
def run(experiment: str, run_name: str, params: dict[str, Any]) -> Iterator[Any]:
    import mlflow

    MLRUNS.mkdir(exist_ok=True)
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", f"sqlite:///{MLRUNS / 'mlflow.db'}"))
    if mlflow.get_experiment_by_name(experiment) is None:
        mlflow.create_experiment(experiment, artifact_location=(MLRUNS / "artifacts" / experiment).as_uri())
    mlflow.set_experiment(experiment)
    with mlflow.start_run(run_name=run_name) as r:
        mlflow.log_params({k: str(v)[:250] for k, v in params.items()})
        yield r


def log_metrics(prefix: str, metrics: dict[str, Any]) -> None:
    import mlflow

    flat = {
        f"{prefix}.{k}": float(v) for k, v in metrics.items() if isinstance(v, (int, float)) and not isinstance(v, bool)
    }
    if flat:
        mlflow.log_metrics(flat)
