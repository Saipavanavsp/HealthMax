"""Fall-like event detection on a stream of motion samples.

Candidate moments are acceleration peaks above ``candidate_g`` (at least 3 s apart). Each candidate gets a
6-second window centred on the peak, which is scored by the rule detector and, when a trained model exists,
by the classifier (gradient boosting on phase features, or a small 1-D CNN on the raw window - whichever
won on validation). Confidence is the classifier probability when available, otherwise the rule score;
both are always returned. The same scanning code is used for evaluation (``scan``).
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from healthmax_ml.constants import FALL_SAMPLE_RATE_HZ, FALL_WINDOW_SECONDS
from healthmax_ml.feature_engineering.fall_features import feature_vector
from healthmax_ml.inference.fall_rules import RuleThresholds, evaluate
from healthmax_ml.models.registry import ArtifactError, ArtifactStore
from healthmax_ml.preprocessing.signals import AccUnit, SignalError, acc_to_g, as_matrix, magnitude, resample

WINDOW = int(FALL_WINDOW_SECONDS * FALL_SAMPLE_RATE_HZ)
MIN_GAP_S = 3.0


@dataclass(slots=True)
class Candidate:
    peak_time_s: float
    fall_like: bool
    confidence: float
    rule_score: float
    rule_fall_like: bool
    model_probability: float | None
    criteria: list[dict[str, object]]
    phases: dict[str, Any]


def candidate_peaks(
    sig: np.ndarray, fs: float = FALL_SAMPLE_RATE_HZ, candidate_g: float = 1.8, max_candidates: int = 20
) -> list[int]:
    """Indexes of acceleration-magnitude peaks >= candidate_g, strongest first, >= MIN_GAP_S apart."""
    svm = magnitude(sig[:, :3])
    peaks: list[int] = []
    for i in np.argsort(-svm):
        if svm[i] < candidate_g or len(peaks) >= max_candidates:
            break
        if all(abs(int(i) - p) >= MIN_GAP_S * fs for p in peaks):
            peaks.append(int(i))
    return sorted(peaks)


def window_at(sig: np.ndarray, peak: int, n: int = WINDOW) -> np.ndarray:
    start = peak - n // 2
    return sig[np.clip(np.arange(start, start + n), 0, len(sig) - 1)].astype(np.float32)  # edge-pad


def scan(
    sig: np.ndarray,
    score: Callable[[np.ndarray], float],
    threshold: float,
    fs: float = FALL_SAMPLE_RATE_HZ,
    candidate_g: float = 1.8,
) -> list[tuple[float, float]]:
    """(peak_time_s, score) of every candidate whose score >= threshold. Used by the stream evaluation."""
    out = []
    for p in candidate_peaks(sig, fs, candidate_g):
        s = score(window_at(sig, p))
        if s >= threshold:
            out.append((p / fs, s))
    return out


class FallDetector:
    def __init__(self, store: ArtifactStore | None, version: str | None = None):
        self.meta: dict[str, Any] | None = None
        self._predict: Callable[[np.ndarray], float] | None = None
        self.classifier_kind: str | None = None
        if store is not None:
            try:
                self.meta = store.metadata("fall", version)
                served = self.meta.get("served_classifier", "classifier")
                spec = self.meta["models"][served]
                if spec["kind"] == "onnx":
                    sess = store.onnx_session("fall", spec["file"], self.meta["version"])

                    def _cnn(w: np.ndarray, _s: Any = sess) -> float:
                        logits = _s.run(None, {"signals": w[None].astype(np.float32)})[0][0]
                        e = np.exp(logits - logits.max())
                        return float(e[1] / e.sum())

                    self._predict = _cnn
                else:
                    clf = store.load_joblib("fall", spec["file"], self.meta["version"])
                    self._predict = lambda w, _c=clf: float(_c.predict_proba(feature_vector(w)[None])[0, 1])
                self.classifier_kind = served
            except (ArtifactError, KeyError):
                self.meta, self._predict = None, None
        self.thresholds = RuleThresholds()

    @property
    def version(self) -> str | None:
        return self.meta["version"] if self.meta else None

    def prepare(self, acc: object, gyro: object | None, sample_rate_hz: float, acc_unit: AccUnit = "g") -> np.ndarray:
        a = acc_to_g(as_matrix(acc, 3, "acc"), acc_unit)
        if gyro is not None:
            g = as_matrix(gyro, 3, "gyro")
            if len(g) != len(a):
                raise SignalError("acc and gyro must have the same number of samples")
            sig = np.hstack([a, g])
        else:
            sig = np.hstack([a, np.zeros_like(a)])
        sig = resample(sig, sample_rate_hz, FALL_SAMPLE_RATE_HZ)
        if len(sig) < 2 * FALL_SAMPLE_RATE_HZ:
            raise SignalError("At least 2 seconds of data is needed")
        return sig

    def detect(
        self,
        acc: object,
        gyro: object | None,
        sample_rate_hz: float,
        acc_unit: AccUnit = "g",
        sensitivity: float = 0.5,
        candidate_g: float = 1.8,
        use_classifier: bool = True,
    ) -> list[Candidate]:
        """``use_classifier=False`` forces the transparent rule detector (e.g. without AI consent)."""
        fs = FALL_SAMPLE_RATE_HZ
        sig = self.prepare(acc, gyro, sample_rate_hz, acc_unit)
        predict = self._predict if use_classifier else None
        out: list[Candidate] = []
        for p in candidate_peaks(sig, fs, candidate_g):
            window = window_at(sig, p)
            rule = evaluate(window, fs, self.thresholds)
            prob = predict(window) if predict is not None else None
            conf = prob if prob is not None else rule.score
            phases = rule.phases.as_dict() if rule.phases is not None else {}
            phases["peak_time_s"] = round(p / fs, 2)
            out.append(
                Candidate(
                    peak_time_s=round(p / fs, 2),
                    fall_like=conf >= sensitivity,
                    confidence=round(conf, 4),
                    rule_score=rule.score,
                    rule_fall_like=rule.fall_like,
                    model_probability=round(prob, 4) if prob is not None else None,
                    criteria=rule.criteria,
                    phases=phases,
                )
            )
        return out
