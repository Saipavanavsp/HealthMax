"""Lazily loaded, process-wide model instances backed by the shared artifact store.

Models are CPU-only at inference time (scikit-learn + ONNX Runtime), so the API never
needs a GPU. Artifacts are checksum-verified by the store before loading.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from pathlib import Path
from typing import Any, TypeVar

from healthmax_ml.models.registry import ArtifactError, ArtifactStore

from app.core import metrics
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger

log = get_logger(__name__)
T = TypeVar("T")


class ModelUnavailableError(AppError):
    status_code = 503
    code = "model_unavailable"


class InferenceTimeoutError(AppError):
    status_code = 504
    code = "inference_timeout"


# Bounded pool: inference never blocks the request thread past the timeout, and at most 4 run concurrently.
_pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="ml-inference")


def with_timeout(fn: Callable[..., T], *args: Any, **kwargs: Any) -> T:
    timeout = get_settings().ml_inference_timeout_seconds
    model = getattr(fn, "__qualname__", type(fn).__name__).split(".")[0]  # e.g. HARPredictor (no inputs)
    with metrics.ai_inference_duration.time(model=model, outcome="ok") as labels:
        future = _pool.submit(fn, *args, **kwargs)
        try:
            return future.result(timeout=timeout)
        except FutureTimeout as exc:
            future.cancel()
            labels["outcome"] = "timeout"
            log.warning("ml.inference_timeout", fn=getattr(fn, "__qualname__", str(fn)), timeout_s=timeout)
            raise InferenceTimeoutError(
                f"The model did not finish within {timeout:g} seconds. Try a shorter recording."
            ) from exc
        except Exception:
            labels["outcome"] = "error"
            raise


_lock = threading.Lock()
_cache: dict[str, Any] = {}


def store() -> ArtifactStore:
    return ArtifactStore(Path(get_settings().ml_model_dir))


def _get(key: str, factory: Any) -> Any:
    with _lock:
        if key not in _cache:
            try:
                _cache[key] = factory()  # checksum-verified by the artifact store before loading
            except Exception as exc:
                metrics.model_loads.inc(model=key, outcome="error")
                log.warning("ml.model_load_failed", model=key, error_type=type(exc).__name__)
                raise
            metrics.model_loads.inc(model=key, outcome="ok")
            log.info("ml.model_loaded", model=key)
        return _cache[key]


def har_predictor() -> Any:
    from healthmax_ml.inference.har import HARPredictor

    try:
        return _get("har", lambda: HARPredictor(store()))
    except ArtifactError as exc:
        log.warning("ml.har_unavailable", error=str(exc))
        raise ModelUnavailableError(
            "No trained activity-recognition model is installed. Train one with "
            "`python -m healthmax_ml.training.train_har` (see docs/ml.md)."
        ) from exc


def fall_detector() -> Any:
    from healthmax_ml.inference.fall import FallDetector

    def make() -> Any:
        # Falls back to rules only when no trained classifier can be used (FallDetector handles that). Phase 9: when
        # a classifier IS installed but fails verification (checksum, missing file), that fallback is no longer
        # silent: it is logged and counted, and /readyz already reports the model check as failed.
        s = store()
        detector = FallDetector(s)
        if detector.meta is None:
            try:
                s.metadata("fall")
            except ArtifactError:
                return detector  # no classifier installed: rules-only by design
            metrics.model_loads.inc(model="fall_classifier", outcome="error")
            log.warning("ml.fall_classifier_unusable", fallback="rules")
        return detector

    return _get("fall", make)


def reset() -> None:
    with _lock:
        _cache.clear()


def model_overview() -> list[dict[str, Any]]:
    s = store()
    out: list[dict[str, Any]] = []
    for name in ("har", "fall", "anomaly"):
        try:
            meta = s.metadata(name)
        except ArtifactError as exc:
            out.append({"name": name, "available": False, "reason": str(exc)})
            continue
        out.append({"name": name, "available": True, "metadata": meta})
    return out
