"""Neural-network training: reproducibility, CPU fallback, ONNX parity, architectures and the CUDA check.

Skipped where PyTorch is not installed (the lightweight CI job); runs in the ML training image.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

torch = pytest.importorskip("torch", reason="PyTorch is only installed in the training image")


def _tiny(seed: int, out_dir: Path) -> tuple[np.ndarray, dict[str, Any], Any, np.ndarray]:
    from healthmax_ml.training.cnn import HARCNN
    from healthmax_ml.training.nn import predict_proba, train_classifier

    rng = np.random.default_rng(0)
    X = rng.normal(size=(120, 128, 6)).astype(np.float32)
    y = (X[:, :, 2].mean(axis=1) > 0).astype(int)
    X[y == 1, :, 2] += 0.5
    model, info = train_classifier(
        lambda m, s: HARCNN(m, s, n_classes=2),
        X[:90],
        y[:90],
        X[90:],
        y[90:],
        epochs=3,
        seed=seed,
        out_dir=out_dir,
        force_cpu=True,
    )
    return predict_proba(model, X[90:]), info, model, X


def test_training_is_reproducible_and_runs_on_cpu(tmp_path: Path) -> None:
    p1, info, _, _ = _tiny(11, tmp_path)
    p2, _, _, _ = _tiny(11, tmp_path)
    assert info["device"] == "cpu"  # forced CPU fallback path
    np.testing.assert_allclose(p1, p2, atol=1e-6)  # same seed, same data -> same model


def test_onnx_export_matches_pytorch(tmp_path: Path) -> None:
    from healthmax_ml.training.nn import export_onnx

    _, _, model, X = _tiny(5, tmp_path)
    assert export_onnx(model, X[:16], tmp_path / "m.onnx") < 1e-4


def test_cnn_lstm_and_fall_cnn_shapes() -> None:
    from healthmax_ml.training.cnn import HARCNNLSTM, FallCNN

    mu, sd = torch.zeros(6), torch.ones(6)
    assert HARCNNLSTM(mu, sd)(torch.zeros(2, 128, 6)).shape == (2, 6)
    assert FallCNN(mu, sd)(torch.zeros(2, 300, 6)).shape == (2, 2)


def test_cuda_check_reports_device() -> None:
    from healthmax_ml.check_env import device_report

    r = device_report()
    assert r["torch"] != "not installed" and isinstance(r["cuda_available"], bool)
    if r["cuda_available"]:
        assert r["cuda_kernel_check"] is True  # kernels actually run on this GPU architecture
