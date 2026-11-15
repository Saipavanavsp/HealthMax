"""Activity recognition inference on raw device samples."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Any, Literal

import numpy as np

from healthmax_ml.constants import ACTIVITY_LABELS, HAR_SAMPLE_RATE_HZ, HAR_STEP, HAR_WINDOW
from healthmax_ml.feature_engineering import har_features
from healthmax_ml.models.registry import ArtifactStore
from healthmax_ml.preprocessing.signals import AccUnit, SignalError, acc_to_g, as_matrix, resample, sliding_windows

ModelChoice = Literal["primary", "feature_model", "cnn", "cnn_lstm"]


@dataclass(slots=True)
class WindowPrediction:
    index: int
    start_s: float
    end_s: float
    label: str
    confidence: float
    probabilities: dict[str, float]


class HARPredictor:
    def __init__(self, store: ArtifactStore, version: str | None = None):
        self.meta = store.metadata("har", version)
        self.version = self.meta["version"]
        self._feature_model = store.load_joblib("har", "har_features.joblib", self.version)
        # Every servable network in this version (e.g. cnn, cnn_lstm), each checksum-verified.
        self._onnx: dict[str, Any] = {
            name: store.onnx_session("har", spec["file"], self.version)
            for name, spec in self.meta["models"].items()
            if spec.get("kind") == "onnx" and spec.get("file")
        }

    @property
    def available_models(self) -> list[str]:
        return [k for k, m in self.meta["models"].items() if m.get("file")]

    def _probs(self, windows: np.ndarray, model: str) -> np.ndarray:
        if model == "feature_model":
            return np.asarray(self._feature_model.predict_proba(har_features.extract(windows)))
        sess = self._onnx.get(model)
        if sess is None:
            raise SignalError(f"The '{model}' model is not available in model version {self.version}")
        logits = sess.run(None, {"signals": windows.astype(np.float32)})[0]
        e = np.exp(logits - logits.max(axis=1, keepdims=True))
        return e / e.sum(axis=1, keepdims=True)

    def predict(
        self,
        acc: object,
        gyro: object,
        sample_rate_hz: float,
        acc_unit: AccUnit = "g",
        model: ModelChoice = "primary",
    ) -> tuple[str, list[WindowPrediction]]:
        a = acc_to_g(as_matrix(acc, 3, "acc"), acc_unit)
        g = as_matrix(gyro, 3, "gyro")
        if len(a) != len(g):
            raise SignalError("acc and gyro must have the same number of samples")
        sig = resample(np.hstack([a, g]), sample_rate_hz, HAR_SAMPLE_RATE_HZ)
        windows = sliding_windows(sig, HAR_WINDOW, HAR_STEP).astype(np.float32)
        if len(windows) == 0:
            raise SignalError(
                f"At least {HAR_WINDOW / HAR_SAMPLE_RATE_HZ:.2f} s of data is needed "
                f"(one {HAR_WINDOW}-sample window at 50 Hz)"
            )
        used = self.meta["primary_model"] if model == "primary" else model
        probs = self._probs(windows, used)
        out = []
        for i, p in enumerate(probs):
            k = int(np.argmax(p))
            start = i * HAR_STEP / HAR_SAMPLE_RATE_HZ
            out.append(
                WindowPrediction(
                    index=i,
                    start_s=round(start, 2),
                    end_s=round(start + HAR_WINDOW / HAR_SAMPLE_RATE_HZ, 2),
                    label=ACTIVITY_LABELS[k],
                    confidence=round(float(p[k]), 4),
                    probabilities={ACTIVITY_LABELS[j]: round(float(v), 4) for j, v in enumerate(p)},
                )
            )
        return used, out


def summarize(windows: list[WindowPrediction]) -> dict[str, Any]:
    """Time share per activity, counting each window's non-overlapping 1.28 s hop."""
    hop = HAR_STEP / HAR_SAMPLE_RATE_HZ
    counts = Counter(w.label for w in windows)
    total = len(windows)
    return {
        "dominant_activity": counts.most_common(1)[0][0] if counts else None,
        "seconds_by_activity": {k: round(v * hop, 2) for k, v in counts.items()},
        "share_by_activity": {k: round(v / total, 3) for k, v in counts.items()},
        "mean_confidence": round(float(np.mean([w.confidence for w in windows])), 4) if windows else None,
        "low_confidence_windows": sum(w.confidence < 0.6 for w in windows),
    }
