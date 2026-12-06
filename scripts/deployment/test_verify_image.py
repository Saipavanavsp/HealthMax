"""Unit tests for verify_image.py (Phase 9.3): no Docker, no network, no keys.

    python scripts/deployment/test_verify_image.py

* Crafted cosign outputs: every malformed or mismatching case must fail closed.
* The keyless signer identity is taken from deploy-reusable.yml exactly as the workflow builds it, then matched
  against genuine and hostile certificate identities (other repository, fork, other workflow, other branch, branch
  whose name starts with "main", tag, pull request). cosign matches the pattern with Go's regexp (unanchored search,
  RE2); this pattern uses only syntax that Python's re treats identically.
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import re
import subprocess
import sys
from contextlib import redirect_stdout
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import verify_image as vi  # noqa: E402

DIGEST = "a" * 64
OTHER = "b" * 64
COMMIT = "c" * 40
REF = f"ghcr.io/owner/healthmax-backend@sha256:{DIGEST}"
results: list[bool] = []


def expect(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"\n       {detail}" if detail and not ok else ""))


def args(**kw: object) -> argparse.Namespace:
    base = {
        "key": Path("cosign.pub"),
        "certificate_identity_regexp": None,
        "certificate_oidc_issuer": "https://token.actions.githubusercontent.com",
        "require_attestation": ["cyclonedx", "slsaprovenance1"],
        "offline_test": True,
        "cosign": "path",
        "docker_network": None,
        "expect_commit": None,
    }
    return argparse.Namespace(**{**base, **kw})


def sig(digest: str = DIGEST) -> str:
    return json.dumps([{"critical": {"image": {"docker-manifest-digest": f"sha256:{digest}"}}}])


def att(predicate_type: str, predicate: dict, subject: str = DIGEST) -> str:
    stmt = {"predicateType": predicate_type, "subject": [{"digest": {"sha256": subject}}], "predicate": predicate}
    return json.dumps({"payload": base64.b64encode(json.dumps(stmt).encode()).decode()}) + "\n"


SBOM = att("https://cyclonedx.org/bom", {"components": [{"name": "openssl"}]})
PROV = att(
    "https://slsa.dev/provenance/v1",
    {
        "buildDefinition": {
            "resolvedDependencies": [{"uri": "git+https://github.com/owner/repo", "digest": {"gitCommit": COMMIT}}]
        }
    },
)


def run_with(outputs: dict[str, str | Exception], a: argparse.Namespace, ref: str = REF) -> tuple[bool, str]:
    """Run verify() with cosign replaced by canned outputs keyed by 'verify' / 'cyclonedx' / 'slsaprovenance1'."""

    def fake(cmd: list[str]) -> str:
        key = "verify" if "verify" in cmd else cmd[cmd.index("--type") + 1]
        out = outputs[key]
        if isinstance(out, Exception):
            raise out
        return out

    orig = vi._run
    vi._run = fake  # type: ignore[assignment]
    try:
        vi.verify(ref, a)
        return True, ""
    except Exception as exc:
        return False, f"{type(exc).__name__}: {exc}"
    finally:
        vi._run = orig  # type: ignore[assignment]


def main() -> int:
    good = {"verify": sig(), "cyclonedx": SBOM, "slsaprovenance1": PROV}
    ok, why = run_with(good, args())
    expect("valid signature + SBOM + provenance -> verified", ok, why)
    ok, why = run_with(good, args(expect_commit=COMMIT))
    expect("provenance names the expected commit -> verified", ok, why)

    refused = {
        "mutable tag reference": (good, args(), "ghcr.io/owner/healthmax-backend:latest"),
        "digest with trailing characters": (good, args(), f"ghcr.io/owner/x@sha256:{DIGEST}x"),
        "uppercase digest": (good, args(), f"ghcr.io/owner/x@sha256:{DIGEST.upper()}"),
        "short digest": (good, args(), "ghcr.io/owner/x@sha256:abc"),
        "signature payload names another digest": ({**good, "verify": sig(OTHER)}, args(), REF),
        "no signatures returned": ({**good, "verify": "[]"}, args(), REF),
        "cosign verify fails (invalid / untrusted signature)": (
            {**good, "verify": vi.VerificationError("no matching signatures")},
            args(),
            REF,
        ),
        "cosign timeout": ({**good, "verify": subprocess.TimeoutExpired("cosign", 180)}, args(), REF),
        "malformed cosign output": ({**good, "verify": "not json"}, args(), REF),
        "SBOM attestation for another digest": (
            {**good, "cyclonedx": att("https://cyclonedx.org/bom", {"components": [1]}, OTHER)},
            args(),
            REF,
        ),
        "SBOM attestation without components": (
            {**good, "cyclonedx": att("https://cyclonedx.org/bom", {"components": []})},
            args(),
            REF,
        ),
        "SBOM attestation missing": ({**good, "cyclonedx": vi.VerificationError("none found")}, args(), REF),
        "wrong predicate type under the SBOM name": (
            {**good, "cyclonedx": att("https://spdx.dev/Document", {"components": [1]})},
            args(),
            REF,
        ),
        "provenance attestation missing": (
            {**good, "slsaprovenance1": vi.VerificationError("none found")},
            args(),
            REF,
        ),
        "provenance for another digest": (
            {**good, "slsaprovenance1": att("https://slsa.dev/provenance/v1", {}, OTHER)},
            args(),
            REF,
        ),
        "provenance names another commit": (good, args(expect_commit="d" * 40), REF),
        "provenance without a commit when one is expected": (
            {**good, "slsaprovenance1": att("https://slsa.dev/provenance/v1", {"buildDefinition": {}})},
            args(expect_commit=COMMIT),
            REF,
        ),
        "attestation envelope without payload": ({**good, "cyclonedx": json.dumps({"x": 1}) + "\n"}, args(), REF),
    }
    for name, (outs, a, ref) in refused.items():
        ok, why = run_with(outs, a, ref)
        expect(f"refused: {name}", not ok, "was accepted")

    # main(): unexpected errors fail closed per image and the run continues with the other images
    orig = vi.verify
    calls: list[str] = []

    def boom(ref: str, a: argparse.Namespace) -> list[str]:
        calls.append(ref)
        raise FileNotFoundError("cosign")

    vi.verify = boom  # type: ignore[assignment]
    buf = io.StringIO()
    try:
        with redirect_stdout(buf):
            code = vi.main(["--image", REF, "--image", REF.replace("backend", "frontend"), "--key", "k.pub"])
    finally:
        vi.verify = orig  # type: ignore[assignment]
    expect(
        "unexpected error -> exit 1, both images reported, DO NOT DEPLOY",
        code == 1 and len(calls) == 2 and "DO NOT DEPLOY" in buf.getvalue() and "0/2" in buf.getvalue(),
        buf.getvalue(),
    )
    for bad, why in (
        (["--expect-commit", "abc"], "short commit"),
        (["--expect-commit", COMMIT], "--expect-commit without the provenance requirement"),
        (["--offline-test", "--certificate-identity-regexp", ".*"], "offline mode without a key"),
    ):
        try:
            with redirect_stdout(io.StringIO()), open("/dev/null" if sys.platform != "win32" else "NUL", "w") as null:
                old = sys.stderr
                sys.stderr = null
                try:
                    vi.main(
                        ["--image", REF, *([] if "--certificate-identity-regexp" in bad else ["--key", "k.pub"]), *bad]
                    )
                finally:
                    sys.stderr = old
            expect(f"argument refused: {why}", False, "accepted")
        except SystemExit as e:
            expect(f"argument refused: {why}", e.code == 2)

    # Keyless identity exactly as deploy-reusable.yml builds it: identity="^https://github\.com/${REPO//./\\.}/..."
    wf = (HERE.parents[1] / ".github" / "workflows" / "deploy-reusable.yml").read_text(encoding="utf-8")
    line = next(ln.strip() for ln in wf.splitlines() if ln.strip().startswith('identity="'))
    template = line[len('identity="') : -1]
    expect(
        "workflow pins the signer to deploy-reusable.yml on refs/heads/main, anchored",
        template.startswith("^") and template.endswith("@refs/heads/main$") and "deploy-reusable" in template,
        template,
    )
    expect("workflow passes --expect-commit to the verifier", '--expect-commit "$SHA"' in wf)
    verify_step = wf.index("Verify image signatures, SBOM and provenance")
    expect("verification step comes before any SSH step", verify_step < wf.index("Configure SSH") < wf.index("ssh -i"))

    for repo in ("owner/healthmax", "my.org/heath.max"):
        pattern = template.replace("${REPO//./\\\\.}", repo.replace(".", "\\."))
        rx = re.compile(pattern)
        good_san = f"https://github.com/{repo}/.github/workflows/deploy-reusable.yml@refs/heads/main"
        expect(f"[{repo}] genuine signer accepted", rx.search(good_san) is not None, pattern)
        owner, name = repo.split("/")
        lookalike = repo.replace(".", "x")
        hostile = {
            "other repository": f"https://github.com/{owner}/other/.github/workflows/deploy-reusable.yml@refs/heads/main",
            "fork (other owner)": f"https://github.com/attacker/{name}/.github/workflows/deploy-reusable.yml@refs/heads/main",
            "look-alike repo name (dot as wildcard)": f"https://github.com/{lookalike}/.github/workflows/deploy-reusable.yml@refs/heads/main",
            "other workflow file": f"https://github.com/{repo}/.github/workflows/ci.yml@refs/heads/main",
            "look-alike workflow file": f"https://github.com/{repo}/.github/workflows/deploy-reusableXyml@refs/heads/main",
            "feature branch": f"https://github.com/{repo}/.github/workflows/deploy-reusable.yml@refs/heads/feature",
            "branch named main-evil": f"https://github.com/{repo}/.github/workflows/deploy-reusable.yml@refs/heads/main-evil",
            "tag ref": f"https://github.com/{repo}/.github/workflows/deploy-reusable.yml@refs/tags/main",
            "pull request ref": f"https://github.com/{repo}/.github/workflows/deploy-reusable.yml@refs/pull/1/merge",
            "other host prefix": f"https://evil.example/https://github.com/{repo}/.github/workflows/deploy-reusable.yml@refs/heads/main",
        }
        if "." not in repo:
            hostile.pop("look-alike repo name (dot as wildcard)")
        for what, san in hostile.items():
            expect(f"[{repo}] refused: {what}", rx.search(san) is None, san)

    n = len(results)
    print(f"RESULT {'pass' if all(results) else 'fail'} ({sum(results)}/{n})")
    return 0 if all(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
