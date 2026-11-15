"""Model regression check (Phase 7, Stage 10): artifacts, provenance, inference on every served model, CPU/CUDA.

    docker compose --profile ml run --rm ml python scripts/regression_check.py
    docker compose -f docker-compose.yml -f docker-compose.gpu.yml --profile ml run --rm ml \
        python scripts/regression_check.py

Loads every artifact through the production loaders (SHA-256 verified), runs each servable HAR network and the fall
detector on the bundled demo recordings, checks that a tampered artifact is refused, and reports which execution
providers are available. Exits non-zero on any failure. Uses bundled demo/synthetic recordings only.
"""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
from collections import Counter
from pathlib import Path

import numpy as np

from healthmax_ml.inference.fall import FallDetector
from healthmax_ml.inference.har import HARPredictor
from healthmax_ml.models.registry import ArtifactError, ArtifactStore

ROOT = Path(__file__).resolve().parents[1] / "models" / "artifacts"
failures: list[str] = []


def check(ok: bool, what: str, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {what}{': ' + detail if detail else ''}")
    if not ok:
        failures.append(what)


def main() -> int:
    store = ArtifactStore(ROOT)

    # 1. Checksums and versions.
    for name in ("har", "fall"):
        meta = store.metadata(name)
        for f in meta["files"]:
            store.verified_path(name, f)
        check(True, f"{name} artifacts verified", f"version {meta['version']}, {len(meta['files'])} files")
    anomaly = json.loads(
        (ROOT / "anomaly" / (ROOT / "anomaly" / "CURRENT").read_text().strip() / "metadata.json").read_text()
    )
    check("version" in anomaly, "anomaly evaluation metadata", f"version {anomaly.get('version')}")

    # 2. Tampered artifact is refused (copy of the store, one byte changed).
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(ROOT, Path(tmp) / "a")
        t = ArtifactStore(Path(tmp) / "a")
        v = t.metadata("har")["version"]
        p = Path(tmp) / "a" / "har" / v / "har_cnn.onnx"
        b = bytearray(p.read_bytes())
        b[len(b) // 2] ^= 0xFF
        p.write_bytes(bytes(b))
        try:
            t.verified_path("har", "har_cnn.onnx")
            check(False, "tampered artifact refused")
        except ArtifactError as exc:
            check(True, "tampered artifact refused", str(exc)[:80])

    # 3. Provenance: real vs synthetic training data are labelled, fall model is synthetic-only.
    har_meta, fall_meta = store.metadata("har"), store.metadata("fall")
    check(bool(har_meta.get("data")), "HAR dataset provenance recorded", json.dumps(har_meta.get("data"))[:120])
    fall_ds = json.dumps(fall_meta.get("dataset")).lower()
    check("synthetic" in fall_ds, "fall model labelled as trained on synthetic data", fall_ds[:120])
    lim = " ".join(fall_meta.get("limitations") or []).lower()
    check("up-fall" in lim or "real" in lim, "fall limitations state real-world validation is outstanding", lim[:140])

    # 4. HAR: every servable model on every demo recording.
    har = HARPredictor(store)
    demos = json.loads(store.verified_path("har", "demo_recordings.json").read_text())
    print(f"      HAR models: {har.available_models}; primary: {har_meta['primary_model']}")
    for model in har.available_models:
        labels: Counter[str] = Counter()
        for d in demos:
            used, windows = har.predict(d["acc"], d["gyro"], d["sample_rate_hz"], d["acc_unit"], model=model)
            if used != model:
                check(False, f"HAR {model} was served by the requested model", f"got {used}")
            probs_ok = all(abs(sum(w.probabilities.values()) - 1) < 1e-2 for w in windows)
            if not probs_ok:
                check(False, f"HAR {model} probabilities sum to 1", d["id"])
            labels.update(w.label for w in windows)
        check(
            sum(labels.values()) > 0,
            f"HAR {model} inference on {len(demos)} demo recordings",
            f"{sum(labels.values())} windows, labels {dict(labels.most_common(4))}",
        )
    for name, m in har_meta["models"].items():
        if not m.get("file"):
            check(
                name not in har.available_models,
                f"HAR {name} is evaluation-only (no served artifact)",
                f"test macro-F1 {m.get('metrics', {}).get('macro_f1', m.get('test', {}))}"[:100],
            )

    # 5. Fall detector (rules + served classifier) on the demo recordings.
    fd = FallDetector(store)
    fdemos = json.loads(store.verified_path("fall", "demo_recordings.json").read_text())
    agree = 0
    for d in fdemos:
        res = fd.detect(d["acc"], d.get("gyro"), d["sample_rate_hz"], d["acc_unit"])
        flagged = any(c.fall_like for c in res)
        agree += int(flagged == bool(d["expected_fall_like"]))
    check(
        fd.classifier_kind is not None, "fall classifier loaded", f"served: {fd.classifier_kind}, version {fd.version}"
    )
    check(agree == len(fdemos), "fall-like detection matches every demo label", f"{agree}/{len(fdemos)}")

    # 6. Missing models: the detector degrades to rules only instead of failing.
    with tempfile.TemporaryDirectory() as tmp:
        rules_only = FallDetector(ArtifactStore(Path(tmp)))
        check(rules_only.classifier_kind is None, "missing fall model falls back to rules only")

    # 7. Execution providers: CPU always; CUDA where available (training image with the GPU override).
    import onnxruntime as ort

    prov = ort.get_available_providers()
    check("CPUExecutionProvider" in prov, "ONNX Runtime CPU provider", ", ".join(prov))
    try:
        import torch

        if torch.cuda.is_available():
            from healthmax_ml.training.cnn import HARCNN, HARCNNLSTM

            torch.manual_seed(0)
            x = torch.randn(32, 128, 6)  # (windows, time, channels)
            for cls in (HARCNN, HARCNNLSTM):
                model = cls(torch.zeros(6), torch.ones(6)).eval()
                with torch.no_grad():
                    cpu = model(x)
                    gpu = model.cuda()(x.cuda()).cpu()
                diff = float((cpu - gpu).abs().max())
                check(
                    diff < 1e-3,
                    f"CUDA inference matches CPU ({cls.__name__})",
                    f"{torch.cuda.get_device_name(0)}, max abs diff {diff:.2e}",
                )
        else:
            print("INFO  CUDA not visible in this container (CPU-only run)")
    except ImportError:
        print("INFO  torch not installed (inference-only environment)")

    print(f"\n{'ALL PASSED' if not failures else 'FAILED: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    np.seterr(all="ignore")
    sys.exit(main())
