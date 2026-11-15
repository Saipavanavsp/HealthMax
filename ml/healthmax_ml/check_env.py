"""Print the training environment and verify CUDA before training: ``python -m healthmax_ml.check_env``."""

from __future__ import annotations

import platform


def device_report() -> dict[str, object]:
    info: dict[str, object] = {"python": platform.python_version()}
    try:
        import torch

        info["torch"] = torch.__version__
        info["cuda_available"] = torch.cuda.is_available()
        if torch.cuda.is_available():
            props = torch.cuda.get_device_properties(0)
            info["gpu"] = props.name
            info["vram_gb"] = round(props.total_memory / 1024**3, 1)
            info["compute_capability"] = f"{props.major}.{props.minor}"
            info["cuda_runtime"] = torch.version.cuda
            # A tiny matmul proves kernels for this architecture actually run (not just that a device exists).
            a = torch.randn(256, 256, device="cuda")
            info["cuda_kernel_check"] = bool(torch.isfinite(a @ a).all().item())
            info["bf16_supported"] = torch.cuda.is_bf16_supported()
    except ImportError:
        info["torch"] = "not installed"
    import numpy
    import sklearn

    info["numpy"] = numpy.__version__
    info["scikit_learn"] = sklearn.__version__
    return info


if __name__ == "__main__":
    for k, v in device_report().items():
        print(f"{k:>20}: {v}")
