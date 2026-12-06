"""Offline tests for go_stdlib_crosscheck.py (no Docker, no network).

python scripts/security/test_go_stdlib_crosscheck.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import go_stdlib_crosscheck as gc  # noqa: E402

results: list[bool] = []


def expect(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"\n       {detail}" if detail and not ok else ""))


def buildinfo(version: str) -> bytes:
    """A minimal Go >= 1.18 build-info header: magic, pointer size, flags (inline strings), padding, varint string."""
    head = gc.MAGIC + bytes([8, 0x2]) + b"\x00" * (32 - len(gc.MAGIC) - 2)
    v = version.encode()
    return b"\x7fELF" + b"\x00" * 64 + head + bytes([len(v)]) + v + b"\x00" * 16


def main() -> int:
    expect("parses an inline build-info version", gc.go_version(buildinfo("go1.27.3")) == "go1.27.3")
    expect("rejects a file without build info", gc.go_version(b"\x7fELF" + b"\x00" * 4096) is None)
    expect("rejects a non-Go version string", gc.go_version(buildinfo("notgo")) is None)

    pins = gc.pinned_images()
    compose_pins = set()
    pin_rx = re.compile(r"image:\s*[\"']?([^\s\"'#]+@sha256:[0-9a-f]{64})")
    for f in REPO.glob("docker-compose*.yml"):
        compose_pins |= set(pin_rx.findall(f.read_text(encoding="utf-8")))
    missing = compose_pins - set(pins)
    expect("every digest pin in docker-compose*.yml is re-scanned", not missing, str(missing))
    expect("the cosign verifier image is re-scanned", any("sigstore/cosign" in p for p in pins), str(pins))
    expect("every listed image is digest-pinned", all(re.search(r"@sha256:[0-9a-f]{64}$", p) for p in pins), str(pins))

    wf = (REPO / ".github" / "workflows" / "security-rescan.yml").read_text(encoding="utf-8")
    expect("re-scan derives its image list from the pins", "go_stdlib_crosscheck.py --list-images" in wf)
    expect("re-scan has no hard-coded image list", not re.search(r'"E\d+\|[a-z]', wf))
    expect("re-scan keeps all severities (no --severity filter)", "--severity" not in wf)
    expect("re-scan runs the OSV cross-check", "--trivy-dir rescan" in wf)

    n = len(results)
    print(f"RESULT {'pass' if all(results) else 'fail'} ({sum(results)}/{n})")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
