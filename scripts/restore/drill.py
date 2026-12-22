"""Backup/restore drill with SYNTHETIC data only.

    python scripts/restore/drill.py            # seed -> backup -> isolated restore -> validate -> teardown

1. Registers a synthetic account on the running local stack (http://127.0.0.1:8000) and records three synthetic
   heart-rate readings for it. No real patient data is used or created.
2. Runs scripts/backup/backup.py.
3. Runs scripts/restore/restore.py into the isolated project ``healthmax-drill`` with --check-login, so the
   restored API must accept the synthetic account's password and show exactly its three readings.
4. Prints the measured durations (backup time, restore time = measured recovery time for this data volume).
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backup"))
import hm_ops as ops

API = os.environ.get("HEALTHMAX_API", "http://127.0.0.1:8000")


def _call(method: str, path: str, body: dict | None = None, token: str | None = None) -> dict:
    req = urllib.request.Request(API + path, method=method, data=json.dumps(body).encode() if body else None)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read() or b"null")


def main() -> int:
    encrypted = "--encrypted" in sys.argv[1:]
    stamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    email = f"restore-drill-{stamp}@example.org"
    password = "Drill-" + secrets.token_urlsafe(18)  # synthetic, never printed
    ops.log(f"seeding synthetic account {email} with 3 synthetic readings")
    _call(
        "POST",
        "/api/v1/auth/register",
        {"email": email, "password": password, "full_name": "Restore Drill (synthetic)"},
    )
    tok = _call("POST", "/api/v1/auth/login", {"email": email, "password": password})["access_token"]
    now = datetime.now(UTC).replace(microsecond=0)
    for i, bpm in enumerate((61, 64, 67)):
        _call(
            "POST",
            "/api/v1/health/measurements",
            {
                "metric_type": "heart_rate",
                "value": bpm,
                "measured_at": (now - timedelta(minutes=10 * (i + 1))).isoformat(),
                "notes": "synthetic drill reading",
            },
            token=tok,
        )

    here = Path(__file__).resolve()
    keydir = Path(tempfile.mkdtemp(prefix="healthmax-drill-keys-")) if encrypted else None
    backup_cmd = [sys.executable, str(here.parents[1] / "backup" / "backup.py")]
    if keydir is not None:
        recipients = _ephemeral_keys(keydir)
        backup_cmd += ["--encrypt", "--recipients", str(recipients)]
    try:
        b = subprocess.run(backup_cmd, capture_output=True, text=True)
        print(ops.redact(b.stdout), end="")
        if b.returncode:
            print(ops.redact(b.stderr), file=sys.stderr)
            return b.returncode
        target = Path(
            next(
                line.split("backup complete: ")[1].rsplit(" (", 1)[0]
                for line in b.stdout.splitlines()
                if "backup complete: " in line
            )
        )
        name = target.name.removesuffix(".tar.age")
        restore_cmd = [
            sys.executable,
            str(here.parent / "restore.py"),
            str(target),
            "--project",
            "healthmax-drill",
            "--confirm",
            name,
            "--replace",
            "--teardown",
            "--check-login",
            email,
        ]
        extra: dict[str, object] = {}
        if keydir is not None:
            restore_cmd += ["--identity", str(keydir / "primary.key")]
            extra = _encryption_checks(target, keydir)
        env = {**os.environ, "HEALTHMAX_DRILL_PASSWORD": password}
        r = subprocess.run(restore_cmd, capture_output=True, text=True, env=env)
        print(ops.redact(r.stdout), end="")
        if r.returncode:
            print(ops.redact(r.stderr), file=sys.stderr)
            return r.returncode
        work = target.parent / name
        report = ops.read_json(work / "restore-healthmax-drill" / "restore-report.json")
        app = report["application"]
        ok = (
            app.get("login_status") == 200
            and app.get("measurements_visible") == 3
            and all(v is True for v in extra.values())
        )
        print(
            json.dumps(
                {
                    "drill": "passed" if ok else "FAILED",
                    "mode": "encrypted (age, ephemeral test keys)" if keydir else "plaintext",
                    "backup": name,
                    "restore_seconds": report["total_seconds"],
                    "restore_steps_seconds": report["steps"],
                    "tables": report["row_counts"]["tables"],
                    "rows": report["row_counts"]["rows"],
                    "objects": report["objects"],
                    "synthetic_login_status": app.get("login_status"),
                    "synthetic_readings_restored": app.get("measurements_visible"),
                    **extra,
                },
                indent=2,
            )
        )
        return 0 if ok else 1
    finally:
        if keydir is not None:
            shutil.rmtree(keydir, ignore_errors=True)  # ephemeral test keys: destroyed
            for leftover in (ops.REPO / "backups").glob(f"{locals().get('name', '#')}.tar.age*"):
                leftover.unlink()  # encrypted to destroyed test keys: unrecoverable, so not kept
            print("ephemeral test keys and the test archive removed")


def _ephemeral_keys(keydir: Path) -> Path:
    """Two TEST key pairs (primary + recovery) for the drill only; production keys are made offline (see docs)."""
    ops.ensure_tools()
    pubs = []
    for role in ("primary", "recovery"):
        out = subprocess.run(
            ["docker", "run", "--rm", "--network", "none", "--entrypoint", "age-keygen", ops.TOOLS_IMAGE],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        (keydir / f"{role}.key").write_text(out, encoding="utf-8")
        pubs.append(next(ln.split(": ", 1)[1] for ln in out.splitlines() if ln.startswith("# public key: ")))
    recipients = keydir / "recipients.txt"
    recipients.write_text("# drill: ephemeral test recipients\n" + "\n".join(pubs) + "\n", encoding="utf-8")
    return recipients


def _encryption_checks(archive: Path, keydir: Path) -> dict[str, object]:
    """Properties of the encrypted archive, checked before the restore."""
    out: dict[str, object] = {}
    head = archive.read_bytes()[:64]
    out["archive_has_age_header"] = head.startswith(ops.AGE_MAGIC)
    out["plaintext_backup_removed"] = not (archive.parent / archive.name.removesuffix(".tar.age")).exists()
    blob = archive.read_bytes()
    out["no_plaintext_markers_in_archive"] = b"PGDMP" not in blob and b"manifest.json" not in blob
    with tempfile.TemporaryDirectory() as t:
        d = ops.decrypt_archive(archive, keydir / "recovery.key", Path(t) / "x")
        out["recovery_key_decrypts"] = (d / "manifest.json").exists()
    with tempfile.TemporaryDirectory() as t:
        wrong = Path(t) / "wrong.key"
        wrong.write_text(
            subprocess.run(
                ["docker", "run", "--rm", "--network", "none", "--entrypoint", "age-keygen", ops.TOOLS_IMAGE],
                capture_output=True,
                text=True,
            ).stdout,
            encoding="utf-8",
        )
        try:
            ops.decrypt_archive(archive, wrong, Path(t) / "y")
            out["wrong_key_rejected"] = False
        except ops.OpsError:
            out["wrong_key_rejected"] = True
        tampered = Path(t) / "tampered.tar.age"
        data = bytearray(blob)
        data[len(data) // 2] ^= 0xFF
        tampered.write_bytes(bytes(data))
        try:
            ops.decrypt_archive(tampered, keydir / "primary.key", Path(t) / "z")
            out["tampered_archive_rejected"] = False
        except ops.OpsError:
            out["tampered_archive_rejected"] = True
    return out


if __name__ == "__main__":
    raise SystemExit(main())
