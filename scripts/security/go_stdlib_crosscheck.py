"""Independent Go standard-library vulnerability cross-check for the pinned images (Phase 10/13, finding P93-02).

Why: on 2026-11-23 the Trivy database stopped reporting CVE-2026-97054 (GO-2026-6859) although the advisory was
valid and the binaries were affected, so raw scanner counts fell with no image change. This script does not trust a
single scanner database:
  1. lists every digest-pinned image the deployment uses (docker-compose*.yml, plus the cosign verifier image), so
     the weekly re-scan cannot drift from the real pins;
  2. reads the Go toolchain version embedded in each Go binary of each image (Go build info; nothing is executed);
  3. asks OSV (api.osv.dev, public; only Go version numbers are sent) which Go stdlib advisories affect it;
  4. optionally compares with Trivy JSON and reports advisories Trivy does not list ("scanner gaps").

    python scripts/security/go_stdlib_crosscheck.py --list-images
    python scripts/security/go_stdlib_crosscheck.py [--trivy-dir DIR] [--image REF ...] [--json OUT]

Exit 0 always for the report (it is evidence, not a gate) unless --fail-on-gap is given and a gap is found.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MAGIC = b"\xff Go buildinf:"
IMAGE_LINE = re.compile(r"^\s*image:\s*[\"']?([^\s\"'#]+@sha256:[0-9a-f]{64})", re.M)
OSV_BATCH = "https://api.osv.dev/v1/querybatch"


def pinned_images() -> list[str]:
    """Every digest-pinned image referenced by the Compose files, plus the pinned cosign verifier image."""
    found: list[str] = []
    for f in sorted(REPO.glob("docker-compose*.yml")):
        found += IMAGE_LINE.findall(f.read_text(encoding="utf-8"))
    verifier = (REPO / "scripts" / "deployment" / "verify_image.py").read_text(encoding="utf-8")
    found += re.findall(r'"(ghcr\.io/sigstore/cosign/cosign:[^"]+@sha256:[0-9a-f]{64})"', verifier)
    out: list[str] = []
    for ref in found:
        if ref not in out:
            out.append(ref)
    return out


def _varint(b: bytes, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 0x7F) << shift
        if c < 0x80:
            return n, i
        shift += 7


def go_version(data: bytes) -> str | None:
    i = data.find(MAGIC)
    if i < 0 or len(data) < i + 40:
        return None
    if data[i + 15] & 0x2:  # Go >= 1.18: inline length-prefixed version string
        n, j = _varint(data, i + 32)
        v = data[j : j + n].decode(errors="replace")
        return v if v.startswith("go1.") else None
    return None


def go_binaries(image: str) -> dict[str, str]:
    """{path: go version} for every Go binary in the image's filesystem (container created, never started)."""
    if subprocess.run(["docker", "image", "inspect", image], capture_output=True).returncode != 0:
        subprocess.run(["docker", "pull", "-q", image], capture_output=True, check=True)
    cid = subprocess.run(["docker", "create", image], capture_output=True, text=True, check=True).stdout.strip()
    found: dict[str, str] = {}
    try:
        with tempfile.TemporaryDirectory() as d:
            tar = Path(d) / "fs.tar"
            subprocess.run(["docker", "export", "-o", str(tar), cid], check=True)
            with tarfile.open(tar) as tf:
                for m in tf:
                    if not m.isfile() or m.size < 512 * 1024:
                        continue
                    fh = tf.extractfile(m)
                    if fh is None or fh.read(4) != b"\x7fELF":
                        continue
                    v = go_version(b"\x7fELF" + fh.read())
                    if v:
                        found["/" + m.name.lstrip("./")] = v
    finally:
        subprocess.run(["docker", "rm", cid], capture_output=True)
    return found


def osv_stdlib(versions: list[str]) -> dict[str, list[str]]:
    """{go version: [advisory ids]} from OSV for the Go standard library."""
    queries = [{"package": {"ecosystem": "Go", "name": "stdlib"}, "version": v.removeprefix("go")} for v in versions]
    req = urllib.request.Request(
        OSV_BATCH,
        data=json.dumps({"queries": queries}).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "go-stdlib-crosscheck"},
    )
    with urllib.request.urlopen(req, timeout=60) as r:  # fixed public HTTPS endpoint
        results = json.load(r)["results"]
    return {v: sorted(x["id"] for x in (res.get("vulns") or [])) for v, res in zip(versions, results, strict=True)}


def osv_aliases(ids: list[str]) -> dict[str, set[str]]:
    out: dict[str, set[str]] = {}
    for vid in ids:
        with urllib.request.urlopen(f"https://api.osv.dev/v1/vulns/{vid}", timeout=30) as r:
            rec = json.load(r)
        out[vid] = {vid, *rec.get("aliases", [])}
    return out


def trivy_ids(trivy_dir: Path | None, image: str) -> set[str] | None:
    """Vulnerability ids Trivy reported for this image (matched by the ArtifactName in its JSON), if available."""
    if trivy_dir is None:
        return None
    for f in trivy_dir.glob("*.json"):
        try:
            rep = json.loads(f.read_text(encoding="utf-8"))
        except (ValueError, UnicodeDecodeError):
            continue
        if not isinstance(rep, dict) or rep.get("ArtifactName") != image:
            continue
        return {v["VulnerabilityID"] for r in rep.get("Results", []) for v in (r.get("Vulnerabilities") or [])}
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--list-images", action="store_true", help="print the pinned images and exit")
    ap.add_argument("--image", action="append", help="check only these images (default: all pinned images)")
    ap.add_argument("--trivy-dir", type=Path, help="directory of Trivy JSON reports to compare against")
    ap.add_argument("--json", type=Path, help="write the full result as JSON")
    ap.add_argument("--fail-on-gap", action="store_true", help="exit 1 if Trivy misses an OSV stdlib advisory")
    a = ap.parse_args()
    images = a.image or pinned_images()
    if a.list_images:
        print("\n".join(images))
        return 0
    per_image = {img: go_binaries(img) for img in images}
    versions = sorted({v for bins in per_image.values() for v in bins.values()})
    advisories = osv_stdlib(versions) if versions else {}
    aliases = osv_aliases(sorted({i for ids in advisories.values() for i in ids}))
    report, gaps = [], 0
    print("| Image | Go binaries | Go versions | OSV stdlib advisories | Not in Trivy report |")
    print("|---|---|---|---|---|")
    for img, bins in per_image.items():
        vers = sorted(set(bins.values()))
        ids = sorted({i for v in vers for i in advisories.get(v, [])})
        seen = trivy_ids(a.trivy_dir, img)
        missing = [] if seen is None else [i for i in ids if not (aliases.get(i, {i}) & seen)]
        gaps += len(missing)
        report.append(
            {
                "image": img,
                "binaries": bins,
                "advisories": ids,
                "missing_from_trivy": missing,
                "trivy_compared": seen is not None,
            }
        )
        miss = "n/a" if seen is None else (", ".join(missing) or "none")
        print(f"| `{img.split('@')[0]}` | {len(bins)} | {', '.join(vers) or '-'} | {len(ids)} | {miss} |")
    if a.json:
        a.json.write_text(json.dumps(report, indent=1))
    print(f"\nScanner gaps (OSV stdlib advisories absent from the Trivy reports): {gaps}")
    return 1 if (a.fail_on_gap and gaps) else 0


if __name__ == "__main__":
    sys.exit(main())
