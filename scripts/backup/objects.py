"""Document object storage copy, run INSIDE a one-off backend container (it has boto3 and the S3 settings).

    python /ops/objects.py export /backup/objects   # bucket -> files + objects.json (sha256 per object)
    python /ops/objects.py import /backup/objects   # files -> bucket (verifies each file's sha256 first)
    python /ops/objects.py verify /backup/objects   # bucket matches objects.json (count, size, sha256)

Object keys are opaque storage identifiers; no document content or names are printed. Credentials come from the
container environment (S3_*), never from the command line.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path

import boto3
from botocore.config import Config


def _client():  # type: ignore[no-untyped-def]
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT_URL") or None,
        region_name=os.environ.get("S3_REGION", "us-east-1"),
        aws_access_key_id=os.environ["S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["S3_SECRET_ACCESS_KEY"],
        config=Config(signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 3}),
    )


def _bucket() -> str:
    return os.environ.get("S3_BUCKET", "healthmax-documents")


def _keys(s3, bucket: str) -> list[dict]:  # type: ignore[no-untyped-def]
    try:
        s3.head_bucket(Bucket=bucket)
    except Exception:
        return []
    out: list[dict] = []
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=bucket):
        out.extend(page.get("Contents", []))
    return out


def _safe_path(root: Path, key: str) -> Path:
    p = (root / "data" / key).resolve()
    if (root / "data").resolve() not in p.parents:
        raise SystemExit(f"refusing unsafe object key (path traversal): {key[:40]!r}")
    return p


def export(root: Path) -> int:
    s3, bucket = _client(), _bucket()
    manifest: dict[str, dict] = {}
    for obj in _keys(s3, bucket):
        key = obj["Key"]
        body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
        dest = _safe_path(root, key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(body)
        manifest[key] = {"size": len(body), "sha256": hashlib.sha256(body).hexdigest()}
    (root / "objects.json").write_text(json.dumps({"bucket": bucket, "objects": manifest}, indent=2, sort_keys=True))
    print(f"objects exported: {len(manifest)} ({sum(o['size'] for o in manifest.values())} bytes)")
    return 0


def import_(root: Path) -> int:
    s3, bucket = _client(), _bucket()
    manifest = json.loads((root / "objects.json").read_text())["objects"]
    try:
        s3.head_bucket(Bucket=bucket)
    except Exception:
        s3.create_bucket(Bucket=bucket)
    for key, meta in manifest.items():
        body = _safe_path(root, key).read_bytes()
        if hashlib.sha256(body).hexdigest() != meta["sha256"]:
            print(f"checksum mismatch in backup file for object #{list(manifest).index(key)}", file=sys.stderr)
            return 2
        s3.put_object(Bucket=bucket, Key=key, Body=body)
    print(f"objects imported: {len(manifest)}")
    return 0


def verify(root: Path) -> int:
    s3, bucket = _client(), _bucket()
    manifest = json.loads((root / "objects.json").read_text())["objects"]
    live = {o["Key"] for o in _keys(s3, bucket)}
    missing = [k for k in manifest if k not in live]
    bad = 0
    for key, meta in manifest.items():
        if key in live:
            body = s3.get_object(Bucket=bucket, Key=key)["Body"].read()
            bad += len(body) != meta["size"] or hashlib.sha256(body).hexdigest() != meta["sha256"]
    print(
        f"objects verified: expected={len(manifest)} present={len(manifest) - len(missing)} "
        f"checksum_mismatches={bad} extra={len(live - set(manifest))}"
    )
    return 0 if not missing and not bad else 3


if __name__ == "__main__":
    if len(sys.argv) != 3 or sys.argv[1] not in ("export", "import", "verify"):
        raise SystemExit(__doc__)
    root = Path(sys.argv[2])
    root.mkdir(parents=True, exist_ok=True)
    raise SystemExit({"export": export, "import": import_, "verify": verify}[sys.argv[1]](root))
