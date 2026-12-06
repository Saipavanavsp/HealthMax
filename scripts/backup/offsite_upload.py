"""Runs INSIDE a one-off container (boto3). Uploads ONE age-encrypted backup archive and its .json record to the
off-host backup bucket, after checking the bucket protects it. Configuration comes only from BACKUP_S3_* variables.

    python /ops/offsite_upload.py /upload/<name>.tar.age

Refuses unless: the bucket has versioning Enabled AND object lock Enabled with a retention period (bucket default,
or BACKUP_S3_RETENTION_DAYS applied per object). Verifies the upload by re-downloading and hashing it.
Prints object keys, version ids and sizes only.
"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def fail(msg: str, code: int = 1) -> int:
    print(f"error: {msg}", file=sys.stderr)
    return code


def main(path: Path) -> int:
    bucket = os.environ["BACKUP_S3_BUCKET"]
    prefix = os.environ.get("BACKUP_S3_PREFIX", "healthmax/").lstrip("/")
    s3 = boto3.client(
        "s3",
        endpoint_url=os.environ.get("BACKUP_S3_ENDPOINT_URL") or None,
        region_name=os.environ.get("BACKUP_S3_REGION", "us-east-1"),
        aws_access_key_id=os.environ["BACKUP_S3_ACCESS_KEY_ID"],
        aws_secret_access_key=os.environ["BACKUP_S3_SECRET_ACCESS_KEY"],
        config=Config(
            signature_version="s3v4",
            retries={"max_attempts": 5, "mode": "standard"},
            s3={"addressing_style": os.environ.get("BACKUP_S3_ADDRESSING_STYLE", "auto")},
        ),
    )
    # ---- destination must protect backups against deletion and overwrite
    try:
        versioning = s3.get_bucket_versioning(Bucket=bucket).get("Status")
    except ClientError as exc:
        return fail(f"cannot read bucket versioning ({exc.response['Error']['Code']})")
    if versioning != "Enabled":
        return fail(f"bucket versioning is '{versioning or 'off'}'; it must be Enabled", 3)
    try:
        lock = s3.get_object_lock_configuration(Bucket=bucket)["ObjectLockConfiguration"]
    except ClientError as exc:
        return fail(
            f"object lock is not enabled on the bucket ({exc.response['Error']['Code']}); deletion "
            "protection is required",
            3,
        )
    if lock.get("ObjectLockEnabled") != "Enabled":
        return fail("object lock is not enabled on the bucket; deletion protection is required", 3)
    default = (lock.get("Rule") or {}).get("DefaultRetention")
    days = int(os.environ.get("BACKUP_S3_RETENTION_DAYS") or 0)
    mode = os.environ.get("BACKUP_S3_RETENTION_MODE", "COMPLIANCE")
    if mode not in ("COMPLIANCE", "GOVERNANCE"):
        return fail("BACKUP_S3_RETENTION_MODE must be COMPLIANCE or GOVERNANCE", 2)
    if not default and days <= 0:
        return fail(
            "no default retention on the bucket and BACKUP_S3_RETENTION_DAYS unset; uploads would not be "
            "deletion-protected",
            3,
        )

    sidecar = path.with_name(path.name + ".json")
    record = json.loads(sidecar.read_text())
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != record["sha256"] or not data.startswith(b"age-encryption.org/v1"):
        return fail("archive does not match its record or is not age-encrypted")
    extra: dict = {}
    if days > 0:
        extra = {"ObjectLockMode": mode, "ObjectLockRetainUntilDate": datetime.now(UTC) + timedelta(days=days)}
    key = f"{prefix}{path.name}"
    put = s3.put_object(Bucket=bucket, Key=key, Body=data, Metadata={"sha256": digest}, **extra)
    s3.put_object(Bucket=bucket, Key=key + ".json", Body=sidecar.read_bytes(), **extra)
    # ---- verify what the destination stores
    back = (
        s3.get_object(Bucket=bucket, Key=key, VersionId=put["VersionId"])
        if put.get("VersionId")
        else s3.get_object(Bucket=bucket, Key=key)
    )
    if hashlib.sha256(back["Body"].read()).hexdigest() != digest:
        return fail("verification failed: the stored object differs from the local archive")
    print(
        json.dumps(
            {
                "uploaded": key,
                "version_id": put.get("VersionId"),
                "bytes": len(data),
                "retention": f"{mode} {days} days" if days else "bucket default",
                "verified_sha256": True,
            }
        )
    )
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].endswith(".tar.age"):
        raise SystemExit("usage: offsite_upload.py /upload/<name>.tar.age")
    raise SystemExit(main(Path(sys.argv[1])))
