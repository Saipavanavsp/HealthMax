"""Back up HealthMax: PostgreSQL (pg_dump custom format) + document objects, with a checksummed manifest.

    python scripts/backup/backup.py                     # -> backups/<UTC timestamp>/
    python scripts/backup/backup.py --out D:/hm-backups --keep 14

What it does (docs/phase9-backup-restore.md):
  1. pg_dump -Fc inside the db container (a consistent snapshot; no credentials on the host command line)
  2. pg_restore --list on the dump (it can be read back), sha256 of the file
  3. exact row counts per table and the Alembic revision (for comparison after a restore)
  4. every object in the document bucket, each with its sha256 (objects/objects.json)
  5. manifest.json tying it together, and backups/metrics/healthmax_backup.prom for the backup alert

Not included, by design: PostgreSQL roles/passwords (recreated by infrastructure/docker/postgres-roles/roles.sql
from the secret store), Redis (cache, rate-limit counters and pub/sub only), model artifacts (in the image).
Backups contain health data: store them encrypted and off-host (see the doc); this folder is git-ignored.
"""

from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hm_ops as ops


def _metrics(root: Path, ok: bool, started: float, size: int = 0) -> None:
    mdir = root / "metrics"
    mdir.mkdir(parents=True, exist_ok=True)
    path = mdir / "healthmax_backup.prom"
    previous: dict[str, str] = {}
    if path.exists():
        for line in path.read_text().splitlines():
            if line and not line.startswith("#"):
                k, _, v = line.partition(" ")
                previous[k] = v
    now = f"{time.time():.0f}"
    if ok:
        previous["healthmax_backup_last_success_timestamp_seconds"] = now
        previous["healthmax_backup_last_size_bytes"] = str(size)
        previous["healthmax_backup_last_duration_seconds"] = f"{time.time() - started:.1f}"
    else:
        previous["healthmax_backup_last_failure_timestamp_seconds"] = now
    previous["healthmax_backup_last_run_success"] = "1" if ok else "0"
    body = "".join(f"# TYPE {k} gauge\n{k} {v}\n" for k, v in sorted(previous.items()))
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(body.encode())  # LF line endings: the Prometheus text format rejects CRLF (Windows write_text)
    tmp.replace(path)  # atomic for the textfile collector


def run(out_root: Path, project: str, keep: int, recipients: Path | None = None, keep_plaintext: bool = False) -> int:
    started = time.time()
    env = ops.dotenv()
    user, db = env.get("POSTGRES_USER", "healthmax"), env.get("POSTGRES_DB", "healthmax")
    name = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    dest = out_root / name
    dest.mkdir(parents=True, exist_ok=False)
    try:
        ops.log(f"backup {name}: database dump")
        dump = dest / "db.dump"
        with dump.open("wb") as f:
            ops.compose(
                project,
                "exec",
                "-T",
                "db",
                "pg_dump",
                "-U",
                user,
                "-d",
                db,
                "-Fc",
                "-Z",
                "6",
                stdout=f,
                stderr=subprocess.PIPE,
            )
        size = dump.stat().st_size
        if size < 1024:
            raise ops.OpsError(f"database dump is implausibly small ({size} bytes)")
        with dump.open("rb") as f:
            listing = ops.compose(
                project, "exec", "-T", "db", "pg_restore", "--list", stdin=f, capture_output=True
            ).stdout.decode()
        toc_entries = sum(1 for line in listing.splitlines() if line and not line.startswith(";"))
        ops.log(f"  dump {size} bytes, {toc_entries} TOC entries readable by pg_restore")

        counts = ops.row_counts(project)
        alembic = ops.psql(project, "SELECT version_num FROM alembic_version")
        pg_version = ops.psql(project, "SHOW server_version")[0]
        ops.log(f"  {len(counts)} tables, {sum(counts.values())} rows; alembic {alembic}")

        ops.log("backup: document objects")
        objects_dir = dest / "objects"
        objects_dir.mkdir()
        p = ops.compose(
            project,
            "run",
            "--rm",
            "--no-deps",
            "-T",
            "-v",
            f"{objects_dir}:/backup/objects",
            "-v",
            f"{ops.REPO / 'scripts' / 'backup'}:/ops:ro",
            "--entrypoint",
            "python",
            "backend",
            "/ops/objects.py",
            "export",
            "/backup/objects",
            capture_output=True,
        )
        ops.log("  " + p.stdout.decode().strip().splitlines()[-1])
        objects_manifest = ops.read_json(objects_dir / "objects.json")

        manifest = {
            "format": 1,
            "name": name,
            "created_at": datetime.now(UTC).isoformat(),
            "source_project": project,
            "postgres_server_version": pg_version,
            "alembic_revision": alembic,
            "database": {"file": "db.dump", "bytes": size, "sha256": ops.sha256_file(dump), "toc_entries": toc_entries},
            "row_counts": counts,
            "objects": {
                "count": len(objects_manifest["objects"]),
                "bytes": sum(o["size"] for o in objects_manifest["objects"].values()),
                "manifest_sha256": ops.sha256_file(objects_dir / "objects.json"),
            },
            "excluded": ["postgres roles and passwords", "redis", "model artifacts (in the image)"],
            "duration_seconds": round(time.time() - started, 1),
        }
        ops.write_json(dest / "manifest.json", manifest)
        result: Path = dest
        if recipients is not None:
            keys = ops.read_recipients(recipients)
            archive = out_root / f"{name}.tar.age"
            ops.log(f"backup: encrypting with age for {len(keys)} recipients (public keys only on this host)")
            ops.encrypt_dir(dest, recipients, archive)
            ops.write_json(
                out_root / f"{name}.tar.age.json",
                {
                    "format": 1,
                    "name": name,
                    "archive": archive.name,
                    "bytes": archive.stat().st_size,
                    "sha256": ops.sha256_file(archive),
                    "encryption": "age v1 (X25519), multiple recipients",
                    "recipients": keys,  # public keys: identify which private keys can decrypt
                    "created_at": manifest["created_at"],
                    "tables": len(counts),
                    "objects": manifest["objects"]["count"],
                },
            )
            if not keep_plaintext:
                shutil.rmtree(dest)  # the unencrypted copy (health data) is not kept
            ops.log(
                f"  {archive.name}: {archive.stat().st_size} bytes" + ("" if keep_plaintext else "; plaintext removed")
            )
            result = archive
        _metrics(out_root, True, started, size + manifest["objects"]["bytes"])
        ops.log(f"backup complete: {result} ({round(time.time() - started, 1)} s)")
    except Exception as exc:
        _metrics(out_root, False, started)
        if dest.exists():
            failed = dest.with_name(dest.name + ".FAILED")
            dest.rename(failed)  # never mistaken for a usable backup
        else:
            failed = dest
        return ops.fail(f"backup failed ({type(exc).__name__}): {exc}; partial output at {failed}")

    if keep > 0:  # retention: only complete backups made by this tool, newest kept (directories and archives)
        done = sorted(p for p in out_root.iterdir() if p.is_dir() and (p / "manifest.json").exists())
        for old in done[:-keep]:
            shutil.rmtree(old)
            ops.log(f"retention: removed {old.name}")
        archives = sorted(out_root.glob("*.tar.age"))
        for old in archives[:-keep]:
            old.unlink()
            old.with_name(old.name + ".json").unlink(missing_ok=True)
            ops.log(f"retention: removed {old.name} (local copy; off-host copies follow the bucket's own retention)")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=ops.REPO / "backups", help="backup root directory")
    ap.add_argument("--project", default=ops.LIVE_PROJECT, help="compose project to back up")
    ap.add_argument("--keep", type=int, default=0, help="keep the newest N complete backups (0 = keep all)")
    ap.add_argument(
        "--encrypt",
        action="store_true",
        help="write <name>.tar.age (age, to the recipients file) and remove the plaintext copy",
    )
    ap.add_argument(
        "--recipients",
        type=Path,
        default=os.environ.get("BACKUP_AGE_RECIPIENTS_FILE"),
        help="age public keys file (default: BACKUP_AGE_RECIPIENTS_FILE)",
    )
    ap.add_argument("--keep-plaintext", action="store_true", help="with --encrypt, also keep the plaintext folder")
    a = ap.parse_args()
    if a.encrypt and not a.recipients:
        return ops.fail("--encrypt needs --recipients or BACKUP_AGE_RECIPIENTS_FILE (age public keys)", 2)
    if a.encrypt:
        try:
            ops.read_recipients(Path(a.recipients))  # validate before doing any work
        except ops.OpsError as exc:
            return ops.fail(str(exc), 2)
    a.out.mkdir(parents=True, exist_ok=True)
    return run(a.out.resolve(), a.project, a.keep, Path(a.recipients) if a.encrypt else None, a.keep_plaintext)


if __name__ == "__main__":
    raise SystemExit(main())
