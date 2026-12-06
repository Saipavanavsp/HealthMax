"""Private object storage for uploaded documents.

* ``local`` - files under STORAGE_LOCAL_DIR (development, tests). Downloads stream through the API,
  which enforces access control.
* ``s3`` - any S3-compatible store (AWS S3, MinIO). The bucket is private; downloads use short-lived
  presigned URLs issued only after the API has checked access. Server-side encryption is applied when
  S3_SERVER_SIDE_ENCRYPTION is set.
"""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import get_settings

_SAFE_KEY = re.compile(r"^[A-Za-z0-9/_.\-]+$")


class StorageError(RuntimeError):
    pass


def check_key(key: str) -> str:
    if not _SAFE_KEY.match(key) or ".." in key or key.startswith("/"):
        raise StorageError("Invalid storage key")
    return key


class Storage(Protocol):
    def put(self, key: str, data: bytes, content_type: str) -> None: ...
    def get(self, key: str) -> bytes: ...
    def delete(self, key: str) -> None: ...
    def presigned_url(self, key: str, filename: str) -> str | None: ...


class LocalStorage:
    def __init__(self, root: Path):
        self.root = root.resolve()

    def _path(self, key: str) -> Path:
        p = (self.root / check_key(key)).resolve()
        if self.root not in p.parents:
            raise StorageError("Invalid storage key")
        return p

    def put(self, key: str, data: bytes, content_type: str) -> None:
        p = self._path(key)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)

    def get(self, key: str) -> bytes:
        p = self._path(key)
        if not p.exists():
            raise StorageError("Object not found")
        return p.read_bytes()

    def delete(self, key: str) -> None:
        self._path(key).unlink(missing_ok=True)

    def presigned_url(self, key: str, filename: str) -> str | None:
        return None  # served through the authenticated API instead

    def ping(self) -> None:
        """Readiness: the storage directory exists (created on first use, as put() does) and is writable."""
        import os

        self.root.mkdir(parents=True, exist_ok=True)
        if not os.access(self.root, os.W_OK):
            raise StorageError("Storage directory is missing or not writable")


class S3Storage:
    def __init__(self) -> None:
        import boto3
        from botocore.config import Config

        s = get_settings()
        self.bucket = s.s3_bucket
        self.sse = s.s3_server_side_encryption
        self.expires = s.s3_presign_seconds
        creds = {
            "region_name": s.s3_region,
            "aws_access_key_id": s.s3_access_key_id.get_secret_value() if s.s3_access_key_id else None,
            "aws_secret_access_key": s.s3_secret_access_key.get_secret_value() if s.s3_secret_access_key else None,
            # Fail fast when storage is down (Phase 7 recovery: an upload took ~12 s to fail with the defaults).
            "config": Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=3,
                retries={"max_attempts": 2, "mode": "standard"},
            ),
        }
        self.client = boto3.client("s3", endpoint_url=s.s3_endpoint_url, **creds)  # type: ignore[call-overload]
        # Health probes fail fast (Phase 9: with the store stopped, readiness took >5 s with the upload settings).
        probe = {
            **creds,
            "config": Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=1,
                read_timeout=2,
                retries={"max_attempts": 1, "mode": "standard"},
            ),
        }
        self.probe_client = boto3.client("s3", endpoint_url=s.s3_endpoint_url, **probe)  # type: ignore[call-overload]
        # Presigned URLs must name an endpoint the browser can reach (signatures cover the host).
        self.presign_client = boto3.client(  # type: ignore[call-overload]
            "s3", endpoint_url=s.s3_public_endpoint_url or s.s3_endpoint_url, **creds
        )

    def ensure_bucket(self) -> None:
        """The bucket must exist. Since Phase 9 it is created by the one-shot storage-init job with the admin identity;
        the application identity may only use objects in this bucket, so creating it here is a legacy fallback that
        fails with AccessDenied under the least-privilege identity."""
        from botocore.exceptions import ClientError

        try:
            self.client.head_bucket(Bucket=self.bucket)
            return
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") not in ("404", "NoSuchBucket", "NotFound"):
                raise  # e.g. 403: wrong credentials are not a missing bucket
        try:
            self.client.create_bucket(Bucket=self.bucket)
        except ClientError as create_exc:
            raise StorageError(
                "The document bucket does not exist and this identity may not create it. Run the storage-init job "
                "(python -m app.cli prepare-storage with the admin identity)."
            ) from create_exc

    # None = never checked. (Phase 9.3: a 0.0 default skipped the check for the first 10 minutes after the HOST
    # booted, because time.monotonic() counts from boot - exactly the start-up window an open store must be caught in.)
    _auth_checked_at: float | None = None
    _AUTH_RECHECK_S = 600.0

    def _assert_auth_enforced(self) -> None:
        """Fail closed if the store accepts invalid credentials (an open object store would expose every document).
        Checked at most every 10 minutes: one HEAD request with deliberately wrong keys must be refused."""
        import time

        import boto3
        from botocore.config import Config
        from botocore.exceptions import ClientError

        now = time.monotonic()
        if self._auth_checked_at is not None and now - self._auth_checked_at < self._AUTH_RECHECK_S:
            return
        s = get_settings()
        bogus = boto3.client(  # type: ignore[call-overload]
            "s3",
            endpoint_url=s.s3_endpoint_url,
            region_name=s.s3_region,
            aws_access_key_id="healthmax-auth-probe-invalid",
            aws_secret_access_key="healthmax-auth-probe-invalid-secret",  # noqa: S106 - deliberately invalid probe key
            config=Config(
                signature_version="s3v4",
                s3={"addressing_style": "path"},
                connect_timeout=1,
                read_timeout=2,
                retries={"max_attempts": 1, "mode": "standard"},
            ),
        )
        try:
            bogus.head_bucket(Bucket=self.bucket)
        except ClientError as exc:
            status = exc.response.get("ResponseMetadata", {}).get("HTTPStatusCode")
            if status in (401, 403):
                self._auth_checked_at = now
                return
            raise StorageError(f"Unexpected object-store response to invalid credentials ({status})") from exc
        raise StorageError("The object store accepts invalid credentials (authentication is not enforced)")

    def ping(self) -> None:
        """Readiness: the bucket is reachable with these credentials (a HEAD request, no object access), and the store
        rejects invalid credentials."""
        self.probe_client.head_bucket(Bucket=self.bucket)
        self._assert_auth_enforced()

    def put(self, key: str, data: bytes, content_type: str) -> None:
        if self.sse:
            self.client.put_object(
                Bucket=self.bucket,
                Key=check_key(key),
                Body=data,
                ContentType=content_type,
                ServerSideEncryption=self.sse,  # type: ignore[arg-type]  # validated by S3 at runtime
            )
        else:
            self.client.put_object(Bucket=self.bucket, Key=check_key(key), Body=data, ContentType=content_type)

    def get(self, key: str) -> bytes:
        obj = self.client.get_object(Bucket=self.bucket, Key=check_key(key))
        return bytes(obj["Body"].read())

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=check_key(key))

    def presigned_url(self, key: str, filename: str) -> str | None:
        safe = re.sub(r"[^A-Za-z0-9._\- ]", "_", filename)[:120] or "document.pdf"
        return str(
            self.presign_client.generate_presigned_url(
                "get_object",
                Params={
                    "Bucket": self.bucket,
                    "Key": check_key(key),
                    "ResponseContentDisposition": f'attachment; filename="{safe}"',
                    "ResponseContentType": "application/pdf",
                },
                ExpiresIn=self.expires,
            )
        )


@lru_cache
def get_storage() -> Storage:
    s = get_settings()
    if s.storage_backend == "s3":
        store = S3Storage()
        store.ensure_bucket()
        return store
    return LocalStorage(Path(s.storage_local_dir))
