"""Image signing / attestation / verification test (Phase 9.2). Local and isolated; nothing leaves the machine.

    python scripts/deployment/test_image_signing.py

* A private registry (registry 3.1.2, pinned) published on 127.0.0.1 only (for pushes from the host) and also
  attached to an INTERNAL Docker network (no route out of the machine).
* A DISPOSABLE TEST key pair generated inside a container with --network none, password random per run (passed
  via the process environment, never printed). Every container that touches the private key runs on the internal
  network only (Phase 9.3; asserted: no default route). Destroyed at the end. Never used for anything else.
* Offline signing (no transparency log) because nothing may contact public Sigstore services in this test; CI uses
  keyless signing with the public transparency log instead (deploy-reusable.yml).
* Keyless identity matching (repository, workflow, branch) cannot be exercised offline; test_verify_image.py checks
  the workflow's identity pattern against hostile identities.
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
COSIGN = "ghcr.io/sigstore/cosign/cosign:v3.1.4@sha256:0f06154836d2de34f887a5c273506d52ca43edaa1d9e53e6510fa78a48f69c2d"
REGISTRY = "registry:3.1.2@sha256:82f6ff4a7f982960c8aa51617fea3aabc485df6e55cce80d22deb1de36f1bc3c"
TRIVY = "aquasec/trivy:0.69.3@sha256:bcc376de8d77cfe086a917230e818dc9f8528e3c852f7b1aff648949b6258d1c"
ALPINE = "alpine:3.24.4@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf"
NET, INTERNAL, REG, PORT = "p9-sign", "p9-sign-internal", "p9-registry", "5005"
VERIFY = [sys.executable, str(REPO / "scripts" / "deployment" / "verify_image.py")]
POSIX = hasattr(os, "getuid")
EXPECTED = 14 if POSIX else 13  # + the Linux/macOS key-privacy check
results: list[bool] = []


def as_runner() -> list[str]:
    """Run key-handling containers as the invoking user (PR #1 CI: the cosign image's non-root default user could not
    read the 0700 temporary key directory on the Linux runner: `stat cosign.key: permission denied`). This keeps the
    directory private instead of widening its permissions, and never runs the container as root. Windows / Docker
    Desktop bind mounts do not apply Unix permissions, so nothing changes there."""
    if not POSIX:
        return []
    return ["--user", f"{os.getuid()}:{os.getgid()}", "-e", "HOME=/tmp"]


def sh(
    *cmd: str, env: dict | None = None, check: bool = True, input_: str | None = None
) -> subprocess.CompletedProcess:
    p = subprocess.run(list(cmd), capture_output=True, text=True, env=env, input=input_)
    if check and p.returncode != 0:
        raise SystemExit(f"command failed: {cmd[:4]}…: {(p.stderr or p.stdout).strip()[-300:]}")
    return p


def push(src: str, name: str) -> str:
    sh("docker", "tag", src, f"localhost:{PORT}/{name}")
    sh("docker", "push", "-q", f"localhost:{PORT}/{name}")
    out = sh(
        "docker", "buildx", "imagetools", "inspect", f"localhost:{PORT}/{name}", "--format", "{{json .Manifest.Digest}}"
    )
    return f"{REG}:5000/{name.split(':')[0]}@{json.loads(out.stdout)}"


def cosign(keys: Path, env: dict, *args: str) -> subprocess.CompletedProcess:
    return sh(
        "docker",
        "run",
        "--rm",
        "--network",
        INTERNAL,
        *as_runner(),
        "-e",
        "COSIGN_PASSWORD",
        "-v",
        f"{keys}:/k:ro",
        COSIGN,
        *args,
        env=env,
    )


def verify(ref: str, key: Path, *extra: str) -> tuple[int, str]:
    p = sh(
        *VERIFY,
        "--image",
        ref,
        "--key",
        str(key),
        "--offline-test",
        "--cosign",
        "docker",
        "--docker-network",
        INTERNAL,
        *extra,
        check=False,
    )
    return p.returncode, p.stdout.strip()


def expect(name: str, ok: bool, detail: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"\n       {detail}" if detail and not ok else ""))
    reason = next((ln for ln in detail.splitlines() if ln.startswith("FAIL ")), "")
    if ok and reason:  # evidence: why the verifier refused
        print(f"       verifier: {reason[:200]}")


def main() -> int:
    keys = Path(tempfile.mkdtemp(prefix="p9-cosign-test-"))
    wrong = Path(tempfile.mkdtemp(prefix="p9-cosign-wrong-"))
    env = {**os.environ, "COSIGN_PASSWORD": secrets.token_hex(24)}
    sh("docker", "network", "create", NET, check=False)
    sh("docker", "network", "create", "--internal", INTERNAL, check=False)
    sh("docker", "run", "-d", "--name", REG, "--network", NET, "-p", f"127.0.0.1:{PORT}:5000", REGISTRY)
    sh("docker", "network", "connect", INTERNAL, REG)
    try:
        routes = sh("docker", "run", "--rm", "--network", INTERNAL, ALPINE, "ip", "route").stdout
        expect(
            "containers holding the private test key have no route out of the machine (internal network)",
            "default" not in routes,
            routes,
        )
        for d in (keys, wrong):  # disposable TEST keys, no network
            sh(
                "docker",
                "run",
                "--rm",
                "--network",
                "none",
                *as_runner(),
                "-e",
                "COSIGN_PASSWORD",
                "-v",
                f"{d}:/k",
                "-w",
                "/k",
                COSIGN,
                "generate-key-pair",
                env=env,
            )
            (d / "cosign.pub").chmod(0o644)  # the PUBLIC key is mounted read-only into the verifier container
        if POSIX:
            want = [(keys, 0o700), (keys / "cosign.key", 0o600), (wrong, 0o700), (wrong / "cosign.key", 0o600)]
            got = [(str(p), oct(p.stat().st_mode & 0o777), oct(m)) for p, m in want]
            expect(
                "disposable keys stay private (directory 0700, private key 0600) and containers never run as root",
                all(have == exp for _, have, exp in got) and os.getuid() != 0,
                str(got),
            )
        signed = push("healthmax-backup-tools:local", "healthmax-backup-tools:test")
        sig_only = push("healthmax-proxy:local", "healthmax-proxy:test")
        sh("docker", "pull", "-q", ALPINE)
        unsigned = push(ALPINE, "unsigned:test")
        sbom_only = push("healthmax-proxy:local", "sbom-only:test")
        attacker = push(ALPINE, "healthmax-frontend:test")

        # SBOM (CycloneDX) of the signed image and a provenance predicate describing this local build
        sbom = sh(
            "docker",
            "run",
            "--rm",
            "-v",
            "/var/run/docker.sock:/var/run/docker.sock",
            "-v",
            "healthmax-trivy-cache:/root/.cache",
            TRIVY,
            "image",
            "--quiet",
            "--format",
            "cyclonedx",
            "healthmax-backup-tools:local",
        ).stdout
        (keys / "sbom.json").write_text(sbom)
        head = sh("git", "-C", str(REPO), "rev-parse", "HEAD").stdout.strip()
        (keys / "provenance.json").write_text(
            json.dumps(
                {
                    "buildDefinition": {
                        "buildType": "https://healthmax.local/phase9-2/local-test-build",
                        "externalParameters": {"dockerfile": "infrastructure/docker/backup-tools.Dockerfile"},
                        "resolvedDependencies": [{"uri": "git+local/HeathMax", "digest": {"gitCommit": head}}],
                    },
                    "runDetails": {"builder": {"id": "https://healthmax.local/phase9-2/test-harness"}},
                }
            )
        )
        offline = [
            "--use-signing-config=false",
            "--tlog-upload=false",
            "--allow-insecure-registry",
            "--allow-http-registry",
        ]
        cosign(keys, env, "sign", "--yes", "--key", "/k/cosign.key", *offline, signed)
        cosign(
            keys,
            env,
            "attest",
            "--yes",
            "--key",
            "/k/cosign.key",
            "--type",
            "cyclonedx",
            "--predicate",
            "/k/sbom.json",
            *offline,
            signed,
        )
        cosign(
            keys,
            env,
            "attest",
            "--yes",
            "--key",
            "/k/cosign.key",
            "--type",
            "slsaprovenance1",
            "--predicate",
            "/k/provenance.json",
            *offline,
            signed,
        )
        cosign(keys, env, "sign", "--yes", "--key", "/k/cosign.key", *offline, sig_only)  # signature, no attestations
        # signature + SBOM, but no provenance
        cosign(keys, env, "sign", "--yes", "--key", "/k/cosign.key", *offline, sbom_only)
        cosign(
            keys, env, "attest", "--yes", "--key", "/k/cosign.key", "--type", "cyclonedx",
            "--predicate", "/k/sbom.json", *offline, sbom_only,
        )  # fmt: skip
        # an image fully signed and attested, but by an untrusted (attacker) key
        (wrong / "sbom.json").write_text(sbom)
        (wrong / "provenance.json").write_text((keys / "provenance.json").read_text())
        cosign(wrong, env, "sign", "--yes", "--key", "/k/cosign.key", *offline, attacker)
        for kind, pred in (("cyclonedx", "sbom.json"), ("slsaprovenance1", "provenance.json")):
            cosign(
                wrong, env, "attest", "--yes", "--key", "/k/cosign.key", "--type", kind,
                "--predicate", f"/k/{pred}", *offline, attacker,
            )  # fmt: skip
        req = ["--require-attestation", "cyclonedx", "--require-attestation", "slsaprovenance1"]

        code, out = verify(signed, keys / "cosign.pub", *req)
        expect("signed + SBOM + provenance attestations -> verified", code == 0, out)
        print("       " + out.splitlines()[0][:220])
        code, out = verify(signed.split("@")[0] + ":test", keys / "cosign.pub", *req)
        expect("tag reference refused (immutable digest required)", code == 1 and "immutable" in out, out)
        code, out = verify(unsigned, keys / "cosign.pub")
        expect("unsigned image refused", code == 1 and "FAIL" in out, out)
        code, out = verify(signed, wrong / "cosign.pub", *req)
        expect("wrong public key refused", code == 1 and "FAIL" in out, out)
        code, out = verify(sig_only, keys / "cosign.pub", "--require-attestation", "cyclonedx")
        expect("signed image WITHOUT the required SBOM attestation refused", code == 1 and "attestation" in out, out)
        code, out = verify(sbom_only, keys / "cosign.pub", *req)
        expect("signed image with SBOM but WITHOUT provenance refused", code == 1 and "FAIL" in out, out)
        code, out = verify(attacker, keys / "cosign.pub", *req)
        expect("image signed and attested only by an untrusted key refused", code == 1 and "FAIL" in out, out)
        mismatched = signed.split("@")[0] + "@" + unsigned.split("@")[1]  # signed repository, someone else's digest
        code, out = verify(mismatched, keys / "cosign.pub", *req)
        expect("signed repository name with a different digest refused", code == 1 and "FAIL" in out, out)
        code, out = verify(signed, keys / "cosign.pub", *req, "--expect-commit", head)
        expect("provenance names the deployed commit -> verified", code == 0, out)
        code, out = verify(signed, keys / "cosign.pub", *req, "--expect-commit", "0" * 40)
        expect("provenance for another commit refused", code == 1 and "commit" in out, out)
        # tag moved to different content: the signed digest still verifies, the new content does not
        moved = push(ALPINE, "healthmax-backup-tools:test")
        code_new, out_new = verify(moved, keys / "cosign.pub", *req)
        code_old, out_old = verify(signed, keys / "cosign.pub", *req)
        expect(
            "tag moved to other content: new digest refused, original digest still verified",
            code_new == 1 and code_old == 0,
            out_new + " | " + out_old,
        )
        p = sh(*VERIFY, "--image", signed, "--certificate-identity-regexp", ".*", "--offline-test", check=False)
        expect(
            "--offline-test without --key is refused (keyless always uses the transparency log)",
            p.returncode != 0 and "only allowed with --key" in p.stderr,
        )
    finally:
        sh("docker", "rm", "-f", REG, check=False)
        sh("docker", "network", "rm", NET, check=False)
        sh("docker", "network", "rm", INTERNAL, check=False)
        for tag in (
            "healthmax-backup-tools:test",
            "healthmax-proxy:test",
            "unsigned:test",
            "sbom-only:test",
            "healthmax-frontend:test",
        ):
            sh("docker", "rmi", f"localhost:{PORT}/{tag}", check=False)
        shutil.rmtree(keys, ignore_errors=True)
        shutil.rmtree(wrong, ignore_errors=True)
        gone = not keys.exists() and not wrong.exists()
        print(f"disposable test keys destroyed: {gone}; test registry and networks removed")
    ok = all(results) and len(results) == EXPECTED
    print(f"RESULT {'pass' if ok else 'fail'} ({sum(results)}/{len(results)}, expected {EXPECTED})")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
