"""Copy age-encrypted backups to the OFF-HOST backup bucket (Phase 9). Nothing is uploaded unless configured.

    python scripts/backup/offsite.py backups/20261118T120000Z.tar.age --config infrastructure/env/backup-offsite.env
    python scripts/backup/offsite.py --latest --config infrastructure/env/backup-offsite.env

Configuration (a dedicated, git-ignored env file or the process environment; never the application's .env keys):
    BACKUP_S3_BUCKET, BACKUP_S3_ACCESS_KEY_ID, BACKUP_S3_SECRET_ACCESS_KEY   required
    BACKUP_S3_ENDPOINT_URL (unset for AWS S3), BACKUP_S3_REGION, BACKUP_S3_PREFIX (default healthmax/)
    BACKUP_S3_RETENTION_DAYS / BACKUP_S3_RETENTION_MODE (per-object lock; else the bucket's default retention)

Safety rules: only *.tar.age archives (age header and the checksum in the .json record are verified first); the
credentials and endpoint must differ from the application object store; the destination bucket must have versioning
and object lock with retention (checked by offsite_upload.py, which refuses otherwise); the stored object is
re-downloaded and hashed. On success the backup metrics file gets
healthmax_backup_offsite_last_success_timestamp_seconds.
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hm_ops as ops

REQUIRED = ("BACKUP_S3_BUCKET", "BACKUP_S3_ACCESS_KEY_ID", "BACKUP_S3_SECRET_ACCESS_KEY")
OPTIONAL = (
    "BACKUP_S3_ENDPOINT_URL",
    "BACKUP_S3_REGION",
    "BACKUP_S3_PREFIX",
    "BACKUP_S3_RETENTION_DAYS",
    "BACKUP_S3_RETENTION_MODE",
    "BACKUP_S3_ADDRESSING_STYLE",
)


def _config(path: Path | None) -> dict[str, str]:
    cfg = {k: os.environ[k] for k in (*REQUIRED, *OPTIONAL) if os.environ.get(k)}
    if path is not None:
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                if k.strip() in (*REQUIRED, *OPTIONAL) and v.strip():
                    cfg[k.strip()] = v.strip()
    return cfg


def _check(cfg: dict[str, str]) -> str | None:
    missing = [k for k in REQUIRED if not cfg.get(k)]
    if missing:
        return "off-host backup destination not configured (missing " + ", ".join(missing) + "); nothing uploaded"
    app = ops.dotenv()
    if cfg["BACKUP_S3_ACCESS_KEY_ID"] in {app.get("S3_ACCESS_KEY_ID"), app.get("S3_ADMIN_ACCESS_KEY_ID")} - {None, ""}:
        return "BACKUP_S3_ACCESS_KEY_ID is an application object-store key; use a separate backup account"
    if cfg["BACKUP_S3_SECRET_ACCESS_KEY"] in {
        app.get("S3_SECRET_ACCESS_KEY"),
        app.get("S3_ADMIN_SECRET_ACCESS_KEY"),
    } - {None, ""}:
        return "BACKUP_S3_SECRET_ACCESS_KEY is an application object-store secret; use a separate backup account"
    host = (urlsplit(cfg.get("BACKUP_S3_ENDPOINT_URL", "")).hostname or "").lower()
    if host in ("objectstore", "localhost", "127.0.0.1", "::1"):
        return f"BACKUP_S3_ENDPOINT_URL points at the application's own object store ({host}); use off-host storage"
    return None


def _metric(name: str) -> None:
    path = ops.REPO / "backups" / "metrics" / "healthmax_backup.prom"
    lines = [ln for ln in (path.read_text().splitlines() if path.exists() else []) if name not in ln]
    lines += [f"# TYPE {name} gauge", f"{name} {time.time():.0f}"]
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(("\n".join(lines) + "\n").encode())
    tmp.replace(path)


def upload(archive: Path, cfg: dict[str, str], network: str | None) -> int:
    archive = archive.resolve()
    if not archive.name.endswith(".tar.age"):
        return ops.fail("only age-encrypted archives (*.tar.age) are uploaded", 2)
    record = archive.with_name(archive.name + ".json")
    if not record.exists():
        return ops.fail(f"missing {record.name} (written by backup.py --encrypt)", 2)
    with archive.open("rb") as f:
        if f.read(len(ops.AGE_MAGIC)) != ops.AGE_MAGIC:
            return ops.fail("file is not age-encrypted; refusing to upload", 2)
    if ops.sha256_file(archive) != ops.read_json(record)["sha256"]:
        return ops.fail("archive checksum does not match its record", 2)
    env = {**os.environ, **cfg}
    cmd = [
        "docker",
        "run",
        "--rm",
        "--read-only",
        "--tmpfs",
        "/tmp",  # noqa: S108 - a tmpfs inside the container, not a host temp file
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges:true",
        "-v",
        f"{archive.parent}:/upload:ro",
        "-v",
        f"{ops.REPO / 'scripts' / 'backup'}:/ops:ro",
    ]
    if network:
        cmd += ["--network", network]
    for k in cfg:
        cmd += ["-e", k]  # values from the process environment, never on the command line
    cmd += ["--entrypoint", "python", "healthmax-backend:local", "/ops/offsite_upload.py", f"/upload/{archive.name}"]
    p = subprocess.run(cmd, capture_output=True, text=True, env=env)
    print(ops.redact(p.stdout).strip())
    if p.returncode:
        print(ops.redact(p.stderr).strip()[-800:], file=sys.stderr)
        return p.returncode
    _metric("healthmax_backup_offsite_last_success_timestamp_seconds")
    ops.log(f"off-host copy verified: {archive.name}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("archive", nargs="?", type=Path, help="<name>.tar.age")
    ap.add_argument("--latest", action="store_true", help="the newest backups/*.tar.age")
    ap.add_argument("--config", type=Path, help="dedicated env file with BACKUP_S3_* (git-ignored)")
    ap.add_argument("--network", help="docker network for the uploader (tests only; default: bridge)")
    a = ap.parse_args()
    cfg = _config(a.config)
    problem = _check(cfg)
    if problem:
        return ops.fail(problem, 2)
    archive = a.archive
    if a.latest:
        found = sorted((ops.REPO / "backups").glob("*.tar.age"))
        if not found:
            return ops.fail("no encrypted archives in backups/ (run backup.py --encrypt)", 2)
        archive = found[-1]
    if archive is None:
        return ops.fail("give an archive or --latest", 2)
    return upload(archive, cfg, a.network)


if __name__ == "__main__":
    raise SystemExit(main())
