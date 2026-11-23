"""Verify container images before deployment (Phase 9.2): signature + attestations, fail closed.

    # CI / deploy workflow (keyless Sigstore signatures made by this repository's deploy workflow):
    python scripts/deployment/verify_image.py \
        --image ghcr.io/<owner>/healthmax-backend@sha256:<digest> \
        --certificate-identity-regexp '^https://github.com/<owner>/<repo>/\\.github/workflows/deploy-reusable\\.yml@' \
        --certificate-oidc-issuer https://token.actions.githubusercontent.com \
        --require-attestation cyclonedx --require-attestation slsaprovenance1

    # Local test (disposable test key, private test registry, no transparency log):
    python scripts/deployment/verify_image.py --image <registry>/<name>@sha256:<digest> --key cosign.pub --offline-test

Checks for every image (any failure -> exit 1, nothing is deployed):
  1. the reference is immutable: <repo>@sha256:<64 hex> (tags are refused);
  2. `cosign verify` succeeds with the expected identity (keyless) or key (test), and the signed payload names
     exactly this digest;
  3. every required attestation type verifies with the same identity/key and its in-toto subject digest equals the
     image digest; a CycloneDX SBOM attestation must contain components;
  4. with --expect-commit (Phase 9.3), the SLSA provenance names exactly that source commit.
Any unexpected error (cosign missing or timing out, unexpected output) is a failure for that image, never a pass.
Output: image, digest and check names only. Uses cosign from PATH, or the pinned cosign container image.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
import shutil
import subprocess
from pathlib import Path

COSIGN_IMAGE = (
    "ghcr.io/sigstore/cosign/cosign:v3.1.4@sha256:0f06154836d2de34f887a5c273506d52ca43edaa1d9e53e6510fa78a48f69c2d"
)
DIGEST_REF = re.compile(r"^(?P<repo>[a-z0-9][a-z0-9._/:-]*[a-z0-9])@sha256:(?P<hex>[0-9a-f]{64})$")
PREDICATES = {"cyclonedx": "https://cyclonedx.org/bom", "slsaprovenance1": "https://slsa.dev/provenance/v1"}


class VerificationError(RuntimeError):
    pass


def _cosign_cmd(args: argparse.Namespace) -> list[str]:
    if args.cosign == "docker" or (args.cosign == "auto" and not shutil.which("cosign")):
        cmd = ["docker", "run", "--rm"]
        if args.docker_network:
            cmd += ["--network", args.docker_network]
        if args.key:
            cmd += ["-v", f"{Path(args.key).resolve()}:/verify/cosign.pub:ro"]
        return [*cmd, COSIGN_IMAGE]
    return ["cosign"]


def _identity_flags(args: argparse.Namespace, in_container: bool) -> list[str]:
    if args.key:
        flags = ["--key", "/verify/cosign.pub" if in_container else str(args.key)]
    else:
        flags = [
            "--certificate-identity-regexp",
            args.certificate_identity_regexp,
            "--certificate-oidc-issuer",
            args.certificate_oidc_issuer,
        ]
    if args.offline_test:  # local test registry: plain HTTP and no transparency log (never in CI)
        flags += ["--insecure-ignore-tlog=true", "--allow-insecure-registry", "--allow-http-registry"]
    return flags


def _run(cmd: list[str]) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if p.returncode != 0:
        last = (p.stderr.strip().splitlines() or ["(no output)"])[-1]
        raise VerificationError(last[:300])
    return p.stdout


def verify(ref: str, args: argparse.Namespace) -> list[str]:
    m = DIGEST_REF.match(ref)
    if not m:
        raise VerificationError("not an immutable reference (<repo>@sha256:<64 hex> required; tags are refused)")
    digest = f"sha256:{m['hex']}"
    base = _cosign_cmd(args)
    in_container = base[0] == "docker"
    flags = _identity_flags(args, in_container)
    passed: list[str] = ["immutable digest reference"]

    out = _run([*base, "verify", *flags, "--output", "json", ref])
    payloads = json.loads(out)
    signed = {p.get("critical", {}).get("image", {}).get("docker-manifest-digest") for p in payloads}
    if digest not in signed:
        raise VerificationError("signature payload does not name this digest")
    passed.append(f"signature verified ({len(payloads)} signature(s))")

    for kind in args.require_attestation:
        out = _run([*base, "verify-attestation", *flags, "--type", kind, ref])
        ok = False
        for line in out.splitlines():
            if not line.strip():
                continue
            env = json.loads(line)
            stmt = json.loads(base64.b64decode(env["payload"]))
            subjects = {s.get("digest", {}).get("sha256") for s in stmt.get("subject", [])}
            if stmt.get("predicateType", "").startswith(PREDICATES[kind]) and m["hex"] in subjects:
                if kind == "cyclonedx" and not (stmt.get("predicate") or {}).get("components"):
                    raise VerificationError("SBOM attestation has no components")
                if kind == "slsaprovenance1" and args.expect_commit:
                    deps = ((stmt.get("predicate") or {}).get("buildDefinition") or {}).get(
                        "resolvedDependencies"
                    ) or []
                    commits = {(d.get("digest") or {}).get("gitCommit") for d in deps if isinstance(d, dict)}
                    if args.expect_commit not in commits:
                        raise VerificationError("provenance does not name the expected source commit")
                ok = True
        if not ok:
            raise VerificationError(f"no {kind} attestation whose subject is this digest")
        passed.append(f"{kind} attestation verified (subject = image digest)")
    return passed


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--image", action="append", required=True, help="repo@sha256:<digest> (repeatable)")
    ident = ap.add_mutually_exclusive_group(required=True)
    ident.add_argument("--key", type=Path, help="public key (local tests)")
    ident.add_argument("--certificate-identity-regexp", help="keyless: expected signing workflow identity")
    ap.add_argument("--certificate-oidc-issuer", default="https://token.actions.githubusercontent.com")
    ap.add_argument("--require-attestation", action="append", default=[], choices=sorted(PREDICATES))
    ap.add_argument("--offline-test", action="store_true", help="local test registry: HTTP, no transparency log")
    ap.add_argument("--cosign", choices=("auto", "docker", "path"), default="auto")
    ap.add_argument("--docker-network", help="network for the cosign container (local tests)")
    ap.add_argument("--expect-commit", help="40-hex source commit the SLSA provenance must name (deploy workflow)")
    a = ap.parse_args(argv)
    if a.offline_test and not a.key:
        ap.error("--offline-test is only allowed with --key (local tests); keyless verification always uses the tlog")
    if a.expect_commit is not None:
        if not re.fullmatch(r"[0-9a-f]{40}", a.expect_commit):
            ap.error("--expect-commit must be a full 40-character lowercase commit id")
        if "slsaprovenance1" not in a.require_attestation:
            ap.error("--expect-commit needs --require-attestation slsaprovenance1")
    failed = 0
    for ref in a.image:
        name = ref.split("@")[0]
        try:
            checks = verify(ref, a)
            print(f"PASS {name}@{ref.split('@')[-1][:19]}…  " + "; ".join(checks))
        except VerificationError as exc:
            failed += 1
            print(f"FAIL {name}  {exc}")
        except Exception as exc:
            failed += 1
            print(f"FAIL {name}  verification error ({type(exc).__name__})")
    print(f"{len(a.image) - failed}/{len(a.image)} image(s) verified" + ("" if not failed else " — DO NOT DEPLOY"))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
