"""Download and verify public datasets into ``ml/datasets/raw``.

    python -m healthmax_ml.datasets.download uci_har wisdm

UCI HAR is fetched from the official UCI archive; if that host is unreachable the
original files are fetched individually from a public Hugging Face mirror of the
unmodified dataset (``udayl/UCI_HAR``). Either way the files are *structurally
verified* against the published dataset description (window counts, 128 samples
per window, 30 subjects, subject-disjoint train/test split) and their SHA-256 is
written to ``manifest.json`` so later runs can detect changes.

MobiAct cannot be downloaded automatically (the authors require a request form);
see ``docs/ml.md`` for the manual procedure.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import tarfile
import time
import urllib.parse
import urllib.request
import zipfile
from datetime import UTC, datetime
from pathlib import Path

RAW_DIR = Path(__file__).resolve().parents[2] / "datasets" / "raw"

UCI_OFFICIAL = "https://archive.ics.uci.edu/static/public/240/human+activity+recognition+using+smartphones.zip"
UCI_MIRROR = "https://huggingface.co/datasets/udayl/UCI_HAR/resolve/main/"
WISDM_URL = "https://www.cis.fordham.edu/wisdm/includes/datasets/latest/WISDM_ar_latest.tar.gz"

UCI_SIGNALS = [f"{s}_{a}" for s in ("total_acc", "body_gyro") for a in ("x", "y", "z")]


def _uci_files() -> list[str]:
    files = ["README.txt", "activity_labels.txt"]
    for split in ("train", "test"):
        files += [f"{split}/y_{split}.txt", f"{split}/subject_{split}.txt"]
        files += [f"{split}/Inertial Signals/{sig}_{split}.txt" for sig in UCI_SIGNALS]
    return files


def _get(url: str, timeout: int = 120) -> bytes:
    if urllib.parse.urlsplit(url).scheme != "https":  # no file:// or plain-http downloads (Bandit B310)
        raise ValueError(f"Refusing to download from a non-HTTPS URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "healthmax-ml-dataset-fetch/0.3"})
    # Scheme checked above (https only), so the Bandit B310 warning does not apply.
    with urllib.request.urlopen(req, timeout=timeout) as resp:  # nosec B310
        return resp.read()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _write_manifest(dest: Path, source: str, files: list[Path]) -> None:
    manifest = {
        "source": source,
        "downloaded_at": datetime.now(UTC).isoformat(),
        "files": {str(p.relative_to(dest)).replace("\\", "/"): _sha256(p) for p in sorted(files)},
    }
    (dest / "manifest.json").write_text(json.dumps(manifest, indent=2))


def fetch_uci_har() -> Path:
    dest = RAW_DIR / "uci_har" / "UCI HAR Dataset"
    if (dest / "manifest.json").exists():
        print(f"UCI HAR already present at {dest}")
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    source = UCI_OFFICIAL
    try:
        print("Trying official UCI archive...")
        outer = zipfile.ZipFile(io.BytesIO(_get(UCI_OFFICIAL, timeout=60)))
        inner_name = next(n for n in outer.namelist() if n.endswith(".zip"))
        inner = zipfile.ZipFile(io.BytesIO(outer.read(inner_name)))
        for rel in _uci_files():
            data = inner.read(f"UCI HAR Dataset/{rel}")
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_bytes(data)
    except Exception as exc:
        print(f"Official archive unavailable ({type(exc).__name__}); using Hugging Face mirror udayl/UCI_HAR")
        source = "https://huggingface.co/datasets/udayl/UCI_HAR (mirror of the original UCI files)"
        for rel in _uci_files():
            url = UCI_MIRROR + urllib.parse.quote(rel)
            print(f"  {rel}")
            (dest / rel).parent.mkdir(parents=True, exist_ok=True)
            (dest / rel).write_bytes(_get(url))
    verify_uci_har(dest)
    _write_manifest(dest, source, [dest / f for f in _uci_files()])
    print(f"UCI HAR verified and stored at {dest}")
    return dest


def verify_uci_har(root: Path) -> dict[str, object]:
    """Structural checks against the published description of the dataset."""
    import numpy as np

    expected = {"train": 7352, "test": 2947}
    subjects: dict[str, set[int]] = {}
    for split, n in expected.items():
        y = np.loadtxt(root / split / f"y_{split}.txt", dtype=int)
        subj = np.loadtxt(root / split / f"subject_{split}.txt", dtype=int)
        if len(y) != n or len(subj) != n:
            raise ValueError(f"{split}: expected {n} windows, found {len(y)} labels / {len(subj)} subjects")
        if set(np.unique(y)) != {1, 2, 3, 4, 5, 6}:
            raise ValueError(f"{split}: unexpected activity ids {sorted(set(np.unique(y)))}")
        for sig in UCI_SIGNALS:
            arr = np.loadtxt(root / split / "Inertial Signals" / f"{sig}_{split}.txt")
            if arr.shape != (n, 128):
                raise ValueError(f"{split}/{sig}: expected shape ({n}, 128), got {arr.shape}")
        subjects[split] = set(np.unique(subj).tolist())
    if subjects["train"] & subjects["test"]:
        raise ValueError("train and test subjects overlap")
    if len(subjects["train"] | subjects["test"]) != 30:
        raise ValueError("expected 30 subjects in total")
    return {"train_subjects": sorted(subjects["train"]), "test_subjects": sorted(subjects["test"])}


def fetch_wisdm() -> Path:
    dest = RAW_DIR / "wisdm"
    target = dest / "WISDM_ar_v1.1" / "WISDM_ar_v1.1_raw.txt"
    if target.exists():
        print(f"WISDM already present at {target.parent}")
        return target.parent
    dest.mkdir(parents=True, exist_ok=True)
    archive = dest / "WISDM_ar_latest.tar.gz"
    if not archive.exists():
        archive.write_bytes(_get(WISDM_URL, timeout=300))
    with tarfile.open(archive, "r:gz") as tar:
        members = [m for m in tar.getmembers() if m.name.endswith("WISDM_ar_v1.1_raw.txt")]
        if not members:
            raise ValueError("WISDM archive does not contain WISDM_ar_v1.1_raw.txt")
        tar.extractall(dest, members=members, filter="data")
    _write_manifest(dest, WISDM_URL, [target, archive])
    print(f"WISDM stored at {target.parent}")
    return target.parent


# UP-Fall (Martinez-Villasenor et al., Sensors 2019): public Google Drive folder of the authors
# (ID taken from their download script, github.com/renwudao24/har-up). Only the per-trial sensor CSVs
# are fetched; camera image archives are skipped (they show people and are not needed).
UPFALL_FOLDER_ID = "1AItqj3Ue-iv7NSdR7Qta1Ez4spRjCo58"
UPFALL_COMPLETE_ID = "1JBGU5W2uq9rl8h7bJNt2lN4SjfZnFxmQ"  # "Complete Downloads > Data Set" on the HAR-UP site
UPFALL_COMPLETE_NAME = "CompleteDataSet.csv"
UPFALL_TERMS = (
    "UP-Fall Detection Dataset, publicly available from the authors (sites.google.com/up.edu.mx/har-up); "
    "cite Martinez-Villasenor et al., Sensors 19(9):1988, 2019. No explicit data licence is stated: the raw data "
    "is used locally for research and is not redistributed in this repository."
)


def fetch_upfall(max_missing: int = 11) -> Path:
    """Download the 561 UP-Fall sensor CSVs (resumable). Files Google Drive refuses permanently (e.g. a
    per-file download quota) are recorded as missing in the manifest instead of aborting; at most
    ``max_missing`` (2%) may be missing."""
    import gdown  # training extra

    dest = RAW_DIR / "upfall"
    if (dest / "manifest.json").exists():
        print(f"UP-Fall already present at {dest}")
        return dest
    dest.mkdir(parents=True, exist_ok=True)
    complete = dest / UPFALL_COMPLETE_NAME
    if not complete.exists():
        # One request for the authors' consolidated file is far less likely to hit Drive's per-IP throttling
        # than 561 requests. If Drive refuses, download it in a browser from the HAR-UP site ("Complete
        # Downloads" > "Data Set") and save it as ml/datasets/raw/upfall/CompleteDataSet.csv.
        try:
            gdown.download(id=UPFALL_COMPLETE_ID, output=str(complete), quiet=False)
        except Exception as exc:
            complete.unlink(missing_ok=True)
            print(f"Consolidated file not downloadable ({type(exc).__name__}); trying per-trial files.")
    if complete.exists() and complete.stat().st_size > 0:
        return register_upfall_complete(dest)
    listing = dest / "_listing.json"
    if listing.exists():
        entries = json.loads(listing.read_text())
    else:
        print("Listing the UP-Fall folder (sensor CSVs only)...")
        found = gdown.download_folder(id=UPFALL_FOLDER_ID, skip_download=True, quiet=True)
        entries = [
            {"id": e.id, "path": e.path}
            for e in found or []
            if not isinstance(e, str) and e.path.endswith(".csv") and "Camera" not in e.path
        ]
        listing.write_text(json.dumps(entries))
    if len(entries) != 561:  # 17 subjects x 11 activities x 3 trials
        raise ValueError(f"expected 561 sensor CSVs, found {len(entries)}")
    files: list[Path] = []
    missing: list[str] = []
    for i, e in enumerate(entries, 1):
        target = dest / e["path"]
        target.parent.mkdir(parents=True, exist_ok=True)
        for attempt in range(5):  # Google Drive throttles bursts of downloads; back off and resume
            if target.exists() and target.stat().st_size > 0:
                break
            try:
                if gdown.download(id=e["id"], output=str(target), quiet=True) is not None:
                    break
            except Exception as exc:
                print(f"  retry {attempt + 1} for {e['path']}: {type(exc).__name__}")
            time.sleep(min(60, 5 * 2**attempt))
        if target.exists() and target.stat().st_size > 0:
            files.append(target)
        else:
            target.unlink(missing_ok=True)
            missing.append(e["path"])
            print(f"  MISSING after retries: {e['path']}")
        time.sleep(0.3)
        if i % 50 == 0:
            print(f"  {i}/{len(entries)} ({len(missing)} missing)")
    if len(missing) > max_missing:
        raise RuntimeError(f"{len(missing)} files could not be downloaded; rerun later to resume")
    report = verify_upfall(dest)
    _write_manifest(dest, f"Google Drive folder {UPFALL_FOLDER_ID}. {UPFALL_TERMS}", files)
    m = json.loads((dest / "manifest.json").read_text())
    m["missing"] = sorted(missing)
    m["verification"] = report
    (dest / "manifest.json").write_text(json.dumps(m, indent=2))
    print(f"UP-Fall verified ({report}) and stored at {dest}")
    return dest


def register_upfall_complete(dest: Path) -> Path:
    """Verify a consolidated CompleteDataSet.csv (header layout + which trials it contains) and write the
    manifest with its checksum, so the dataset version is recorded like any other download."""
    import pandas as pd

    path = dest / UPFALL_COMPLETE_NAME
    with path.open(encoding="utf-8", errors="replace") as f:
        header, units = f.readline(), f.readline()
    if "BeltAccelerometer" not in header or "(g)" not in units or "(deg/s)" not in units:
        raise ValueError(f"{path.name} does not have the UP-Fall sensor header")
    keys = pd.read_csv(path, header=None, skiprows=2, usecols=[43, 44, 45], dtype=str, keep_default_na=False)
    keys = keys.apply(pd.to_numeric, errors="coerce").dropna().astype(int).drop_duplicates()
    present = {(int(s), int(a), int(t)) for s, a, t in keys.itertuples(index=False)}
    expected = {(s, a, t) for s in range(1, 18) for a in range(1, 12) for t in range(1, 4)}
    report = {
        "trials_present": len(present & expected),
        "trials_expected": len(expected),
        "missing": [f"Subject{s}/Activity{a}/Trial{t}" for s, a, t in sorted(expected - present)],
    }
    _write_manifest(dest, f"{UPFALL_COMPLETE_NAME} (HAR-UP 'Complete Downloads'). {UPFALL_TERMS}", [path])
    m = json.loads((dest / "manifest.json").read_text())
    m["verification"] = report
    m["missing"] = report["missing"]
    (dest / "manifest.json").write_text(json.dumps(m, indent=2))
    print(f"UP-Fall consolidated file verified: {report['trials_present']}/561 trials; stored at {dest}")
    return dest


def verify_upfall(root: Path) -> dict[str, object]:
    """Trial files have the expected two header rows with a waist (belt) IMU in g and deg/s. Returns the
    number of trials present and the list of missing ones (reported, never silently ignored)."""
    present, absent = 0, []
    for s in range(1, 18):
        for a in range(1, 12):
            for t in range(1, 4):
                p = root / f"Subject{s}" / f"Activity{a}" / f"Trial{t}" / f"Subject{s}Activity{a}Trial{t}.csv"
                if not p.exists():
                    absent.append(f"Subject{s}/Activity{a}/Trial{t}")
                    continue
                with p.open(encoding="utf-8", errors="replace") as f:
                    header = f.readline()
                    units = f.readline()
                if "BeltAccelerometer" not in header or "(g)" not in units or "(deg/s)" not in units:
                    raise ValueError(f"unexpected header in {p.relative_to(root)}")
                present += 1
    return {"trials_present": present, "trials_expected": 561, "missing": absent}


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("datasets", nargs="+", choices=["uci_har", "wisdm", "upfall"])
    args = p.parse_args(argv)
    for name in args.datasets:
        {"uci_har": fetch_uci_har, "wisdm": fetch_wisdm, "upfall": fetch_upfall}[name]()
    return 0


if __name__ == "__main__":
    sys.exit(main())
