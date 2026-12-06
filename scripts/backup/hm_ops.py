"""Shared helpers for the HealthMax backup, restore and drill scripts (host side, Python standard library only).

Everything runs through ``docker compose`` so no database or storage credentials are needed on the host command
line: pg_dump/pg_restore/psql run inside the db container over its local socket, and object copies run inside a
one-off backend container that already has the storage credentials in its environment. Nothing here prints a
secret; error output from child processes is filtered for the known secret environment values before display.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
LIVE_PROJECT = "healthmax"  # the `name:` in docker-compose.yml
SECRET_ENV_NAMES = (
    "POSTGRES_PASSWORD",
    "POSTGRES_OWNER_PASSWORD",
    "POSTGRES_APP_PASSWORD",
    "REDIS_PASSWORD",
    "S3_SECRET_ACCESS_KEY",
    "S3_ACCESS_KEY_ID",
    "JWT_SECRET_KEY",
    "METRICS_TOKEN",
    "HEALTHMAX_DRILL_PASSWORD",
    "S3_ADMIN_ACCESS_KEY_ID",
    "S3_ADMIN_SECRET_ACCESS_KEY",
    "BACKUP_S3_ACCESS_KEY_ID",
    "BACKUP_S3_SECRET_ACCESS_KEY",
    "GRAFANA_ADMIN_PASSWORD",
    "ALERT_SMTP_PASSWORD",
)

# ------------------------------------------------------------------ age encryption (Phase 9)
TOOLS_IMAGE = "healthmax-backup-tools:local"  # infrastructure/docker/backup-tools.Dockerfile (age 1.3.2)
AGE_MAGIC = b"age-encryption.org/v1"
_AGE_RECIPIENT = re.compile(r"^age1[0-9a-z]{58}$")


def ensure_tools() -> None:
    have = subprocess.run(["docker", "image", "inspect", TOOLS_IMAGE], capture_output=True).returncode == 0
    if not have:
        log(f"building {TOOLS_IMAGE}")
        subprocess.run(
            [
                "docker",
                "build",
                "-q",
                "-f",
                str(REPO / "infrastructure/docker/backup-tools.Dockerfile"),
                "-t",
                TOOLS_IMAGE,
                str(REPO / "infrastructure/docker"),
            ],
            check=True,
            capture_output=True,
        )


def read_recipients(path: Path) -> list[str]:
    """age PUBLIC keys, one per line (comments allowed). At least two distinct keys: the primary recovery key and the
    separate recovery copy, so losing one private key does not lose the backups. Private keys never live here."""
    if not path.is_file():
        raise OpsError(f"recipients file not found: {path}")
    keys = [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip() and not ln.startswith("#")]
    if any("AGE-SECRET-KEY" in k.upper() for k in keys):
        raise OpsError("the recipients file contains a PRIVATE key; it must hold public keys (age1...) only")
    bad = [k for k in keys if not _AGE_RECIPIENT.match(k)]
    if bad:
        raise OpsError(f"{len(bad)} line(s) in the recipients file are not age public keys")
    if len(set(keys)) < 2:
        raise OpsError("at least two distinct age recipients are required (primary + separate recovery key)")
    return keys


def encrypt_dir(src: Path, recipients_file: Path, out: Path) -> None:
    """tar (in memory stream) -> age (container, no network) -> out. Plaintext never touches disk again."""
    import tarfile

    ensure_tools()
    tmp = out.with_suffix(out.suffix + ".partial")
    with tmp.open("wb") as fout:
        p = subprocess.Popen(
            [
                "docker",
                "run",
                "--rm",
                "-i",
                "--network",
                "none",
                "--read-only",
                "-v",
                f"{recipients_file.resolve()}:/keys/recipients.txt:ro",
                TOOLS_IMAGE,
                "-R",
                "/keys/recipients.txt",
            ],
            stdin=subprocess.PIPE,
            stdout=fout,
            stderr=subprocess.PIPE,
        )
        if p.stdin is None:
            raise OpsError("could not start the encryption container")
        with tarfile.open(fileobj=p.stdin, mode="w|") as tar:
            tar.add(src, arcname=src.name)
        p.stdin.close()
        err = p.stderr.read().decode(errors="replace") if p.stderr else ""
        if p.wait() != 0:
            tmp.unlink(missing_ok=True)
            raise OpsError(f"age encryption failed: {redact(err)[-500:]}")
    with tmp.open("rb") as f:
        if f.read(len(AGE_MAGIC)) != AGE_MAGIC:
            tmp.unlink(missing_ok=True)
            raise OpsError("encrypted output does not start with the age header")
    tmp.replace(out)


def decrypt_archive(archive: Path, identity_file: Path, dest: Path) -> Path:
    """age -d with a PRIVATE key file (from offline media) -> tar stream -> dest. Returns the backup directory."""
    import tarfile

    ensure_tools()
    if not identity_file.is_file():
        raise OpsError(f"identity (private key) file not found: {identity_file}")
    dest.mkdir(parents=True, exist_ok=True)
    with archive.open("rb") as fin:
        p = subprocess.Popen(
            [
                "docker",
                "run",
                "--rm",
                "-i",
                "--network",
                "none",
                "--read-only",
                "-v",
                f"{identity_file.resolve()}:/keys/identity.txt:ro",
                TOOLS_IMAGE,
                "-d",
                "-i",
                "/keys/identity.txt",
            ],
            stdin=fin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
        if p.stdout is None:
            raise OpsError("could not start the decryption container")
        names: list[str] = []
        try:
            with tarfile.open(fileobj=p.stdout, mode="r|") as tar:
                for member in tar:
                    tar.extract(member, dest, filter="data")  # refuses absolute paths, links outside, devices
                    names.append(member.name)
        except tarfile.TarError as exc:
            p.kill()
            raise OpsError(f"decryption failed or archive is corrupt: {type(exc).__name__}") from exc
        err = p.stderr.read().decode(errors="replace") if p.stderr else ""
        if p.wait() != 0:
            raise OpsError(f"age decryption failed (wrong key or altered archive): {redact(err)[-300:]}")
    roots = {n.split("/", 1)[0] for n in names}
    if len(roots) != 1:
        raise OpsError("unexpected archive layout")
    return dest / roots.pop()


# Exact row count of every table in the public schema, in one statement (no data leaves the database).
ROW_COUNTS_SQL = (
    "SELECT table_name || '=' || (xpath('/row/c/text()', query_to_xml(format('SELECT count(*) AS c FROM %I.%I', "
    "table_schema, table_name), false, true, '')))[1]::text FROM information_schema.tables "
    "WHERE table_schema = 'public' AND table_type = 'BASE TABLE' ORDER BY table_name"
)


class OpsError(RuntimeError):
    pass


def dotenv() -> dict[str, str]:
    """Values from the repository .env (used only to know what to redact and the database names)."""
    out: dict[str, str] = {}
    path = REPO / ".env"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def redact(text: str) -> str:
    env = {**dotenv(), **os.environ}
    for name in SECRET_ENV_NAMES:
        value = env.get(name, "")
        if len(value) >= 6:
            text = text.replace(value, f"<{name}>")
    return text


def log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def compose(project: str, *args: str, compose_files: Sequence[Path] = (), **kw: Any) -> subprocess.CompletedProcess:
    cmd = ["docker", "compose", "-p", project, "--project-directory", str(REPO), "-f", str(REPO / "docker-compose.yml")]
    for f in compose_files:
        cmd += ["-f", str(f)]
    cmd += list(args)
    check = kw.pop("check", True)
    kw.setdefault("cwd", REPO)
    proc = subprocess.run(cmd, **kw)
    if check and proc.returncode != 0:
        err = proc.stderr.decode(errors="replace") if isinstance(proc.stderr, bytes) else (proc.stderr or "")
        raise OpsError(f"docker compose {' '.join(args[:2])} failed (exit {proc.returncode}): {redact(err)[-1500:]}")
    return proc


def psql(project: str, sql: str, files: Sequence[Path] = ()) -> list[str]:
    env = dotenv()
    user, db = env.get("POSTGRES_USER", "healthmax"), env.get("POSTGRES_DB", "healthmax")
    p = compose(
        project,
        "exec",
        "-T",
        "db",
        "psql",
        "-X",
        "-q",
        "-At",
        "-v",
        "ON_ERROR_STOP=1",
        "-U",
        user,
        "-d",
        db,
        "-c",
        sql,
        compose_files=files,
        capture_output=True,
    )
    return [line for line in p.stdout.decode().splitlines() if line]


def row_counts(project: str, files: Sequence[Path] = ()) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in psql(project, ROW_COUNTS_SQL, files):
        name, _, n = line.partition("=")
        out[name] = int(n)
    return out


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def fail(msg: str, code: int = 1) -> int:
    print(f"error: {redact(msg)}", file=sys.stderr)
    return code
