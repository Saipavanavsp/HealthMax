"""Shared PyTorch training loop (CUDA when available, CPU fallback), early stopping and ONNX export."""

from __future__ import annotations

import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import f1_score


def device_info() -> dict[str, Any]:
    import torch

    cuda = torch.cuda.is_available()
    return {
        "device": "cuda" if cuda else "cpu",
        "gpu": torch.cuda.get_device_name(0) if cuda else None,
        "bf16": bool(cuda and torch.cuda.is_bf16_supported()),
        "torch": torch.__version__,
    }


def train_classifier(
    build: Callable[[Any, Any], Any],
    Xtr: np.ndarray,
    ytr: np.ndarray,
    Xva: np.ndarray,
    yva: np.ndarray,
    epochs: int,
    seed: int,
    out_dir: Path,
    batch_size: int = 64,
    lr: float = 1e-3,
    class_weights: np.ndarray | None = None,
    augment: bool = True,
    force_cpu: bool = False,
) -> tuple[Any, dict[str, Any]]:
    """Train with AdamW + cosine schedule; keep the epoch with the best validation macro-F1."""
    import torch
    from torch.utils.data import DataLoader, TensorDataset

    torch.manual_seed(seed)
    np.random.seed(seed)
    torch.backends.cudnn.benchmark = False
    torch.backends.cudnn.deterministic = True
    dev = torch.device("cuda" if torch.cuda.is_available() and not force_cpu else "cpu")
    use_amp = dev.type == "cuda" and torch.cuda.is_bf16_supported()
    flat = Xtr.reshape(-1, Xtr.shape[2])
    model = build(torch.tensor(flat.mean(axis=0)), torch.tensor(flat.std(axis=0) + 1e-6)).to(dev)
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=1e-4)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    weight = torch.tensor(class_weights, dtype=torch.float32, device=dev) if class_weights is not None else None
    loss_fn = torch.nn.CrossEntropyLoss(weight=weight, label_smoothing=0.05)
    gen = torch.Generator().manual_seed(seed)
    dl = DataLoader(
        TensorDataset(torch.tensor(Xtr), torch.tensor(ytr)), batch_size=batch_size, shuffle=True, generator=gen
    )
    xva_t = torch.tensor(Xva).to(dev)
    best = {"f1": -1.0, "epoch": 0}
    history = []
    ckpt = out_dir / f"_best_{seed}.pt"
    t0 = time.time()
    for ep in range(1, epochs + 1):
        model.train()
        total = 0.0
        for xb, yb in dl:
            xb, yb = xb.to(dev), yb.to(dev)
            if augment:  # amplitude scaling and sensor noise
                xb = xb * (1 + 0.1 * torch.randn(xb.size(0), 1, xb.size(2), device=dev)) + 0.01 * torch.randn_like(xb)
            opt.zero_grad(set_to_none=True)
            with torch.autocast(device_type=dev.type, dtype=torch.bfloat16, enabled=use_amp):
                loss = loss_fn(model(xb), yb)
            loss.backward()
            opt.step()
            total += float(loss.detach()) * len(xb)
        sched.step()
        model.eval()
        with torch.no_grad():
            pred = model(xva_t).argmax(1).cpu().numpy()
        f1 = float(f1_score(yva, pred, average="macro"))
        history.append({"epoch": ep, "train_loss": round(total / len(ytr), 4), "val_macro_f1": round(f1, 4)})
        if f1 > best["f1"]:
            best = {"f1": f1, "epoch": ep}
            torch.save(model.state_dict(), ckpt)
    model.load_state_dict(torch.load(ckpt, map_location=dev, weights_only=True))  # tensors only, no pickled code
    ckpt.unlink()
    info = {
        **device_info(),
        "device": str(dev),
        "mixed_precision": "bf16" if use_amp else "off",
        "epochs": epochs,
        "best_epoch": best["epoch"],
        "val_macro_f1": round(best["f1"], 4),
        "train_seconds": round(time.time() - t0, 1),
        "parameters": int(sum(p.numel() for p in model.parameters())),
        "history": history,
    }
    return model.eval(), info


def predict_proba(model: Any, X: np.ndarray, batch: int = 512) -> np.ndarray:
    import torch

    model = model.to("cpu").float().eval()
    out = []
    with torch.no_grad():
        for i in range(0, len(X), batch):
            out.append(torch.softmax(model(torch.tensor(X[i : i + batch])), dim=1).numpy())
    return np.concatenate(out)


def export_onnx(model: Any, sample: np.ndarray, path: Path) -> float:
    """Export to ONNX and return the max |difference| against PyTorch on ``sample`` (parity check)."""
    import onnxruntime as ort
    import torch

    cpu_model = model.to("cpu").float().eval()
    torch.onnx.export(
        cpu_model,
        (torch.tensor(sample[:8]),),
        str(path),
        input_names=["signals"],
        output_names=["logits"],
        dynamic_axes={"signals": {0: "batch"}, "logits": {0: "batch"}},
        opset_version=17,
        dynamo=False,
    )
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    with torch.no_grad():
        ref = cpu_model(torch.tensor(sample)).numpy()
    got = sess.run(None, {"signals": sample.astype(np.float32)})[0]
    return float(np.abs(ref - got).max())
