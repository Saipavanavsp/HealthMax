"""Operational CLI.

Create the first administrator (admins cannot self-register):

    python -m app.cli create-admin --email admin@example.org --name "Site Admin"

The password is read from the ``HEALTHMAX_ADMIN_PASSWORD`` environment variable
or prompted for interactively; it is never accepted as a command-line argument
(which would leak into shell history and process listings).
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError

from app.core.exceptions import ConflictError
from app.db.session import get_sessionmaker
from app.schemas.user import validate_password_strength
from app.services.auth_service import create_admin


def _create_admin(args: argparse.Namespace) -> int:
    try:
        # Same validation as the login endpoint, so the account can actually sign in.
        email = TypeAdapter(EmailStr).validate_python(args.email)
    except ValidationError:
        print("error: not a valid email address (reserved domains such as .local are rejected)", file=sys.stderr)
        return 2
    password = os.environ.get("HEALTHMAX_ADMIN_PASSWORD") or getpass.getpass("Admin password: ")
    try:
        validate_password_strength(password)
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    with get_sessionmaker()() as db:
        try:
            user = create_admin(db, email=email, password=password, full_name=args.name)
        except ConflictError as exc:
            print(f"error: {exc.message}", file=sys.stderr)
            return 1
    print(f"Created administrator {user.id}")
    return 0


def _reindex(args: argparse.Namespace) -> int:
    """Re-process documents synchronously (e.g. after changing EMBEDDING_MODEL). Default: only stale ones."""
    from sqlalchemy import select

    from app.models.documents import Document, DocumentStatus
    from app.rag.embeddings import active_model_id
    from app.services.document_service import process_document

    model = active_model_id()
    with get_sessionmaker()() as db:
        stmt = select(Document).where(Document.status.in_([DocumentStatus.COMPLETED, DocumentStatus.FAILED]))
        docs = [
            d for d in db.scalars(stmt) if args.all or d.embedding_model != model or d.status is DocumentStatus.FAILED
        ]
        for d in docs:
            d.status, d.processing_stage, d.attempts = DocumentStatus.PENDING, "queued", 0
        db.commit()
        ids = [d.id for d in docs]
    print(f"Reindexing {len(ids)} document(s) with {model} ...")
    failed = 0
    for i, doc_id in enumerate(ids, 1):
        process_document(doc_id)
        with get_sessionmaker()() as db:
            done = db.get(Document, doc_id)
            ok = done is not None and done.status is DocumentStatus.COMPLETED
            failed += not ok
            print(f"  [{i}/{len(ids)}] {doc_id}: {done.status.value if done else 'missing'}")
    return 1 if failed else 0


def _prepare_runtime(_: argparse.Namespace) -> int:
    """Create the objects the API would otherwise create at runtime (run after `alembic upgrade head`, as the schema
    owner): the LangGraph checkpoint tables and the vector index for the configured embedding model. Idempotent."""
    from app.agents import graph
    from app.core.config import get_settings
    from app.rag.embeddings import active_model_id
    from app.rag.retrieval import ensure_vector_index

    graph.prepare_schema()
    print("Agent checkpoint tables: ready")
    with get_sessionmaker()() as db:
        if db.get_bind().dialect.name == "postgresql":
            model = active_model_id()
            # EMBEDDING_DIM (checked against every vector at runtime), so the model itself is not loaded here.
            ensure_vector_index(db, model, get_settings().embedding_dim)
            from sqlalchemy import text

            from app.rag.retrieval import hnsw_index_name

            if not db.scalar(text("SELECT 1 FROM pg_indexes WHERE indexname = :n"), {"n": hnsw_index_name(model)}):
                print(
                    f"error: the vector index for {model} could not be created (is this the owner role?)",
                    file=sys.stderr,
                )
                return 1
            print(f"Vector index for {model}: ready")
            # Least privilege: the runtime role (infrastructure/docker/postgres-roles/roles.sql) gets DML on new
            # tables through default privileges, but never needs to write the migration bookkeeping.
            if db.scalar(
                text(
                    "SELECT to_regclass('alembic_version') IS NOT NULL "
                    "AND EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'healthmax_app')"
                )
            ):
                db.execute(text("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM healthmax_app"))
                db.commit()
                print("Runtime role cannot modify alembic_version: ok")
    return 0


def _prepare_storage(_: argparse.Namespace) -> int:
    """Create and warm up the document bucket with the ADMIN identity (S3_ADMIN_ACCESS_KEY_ID / _SECRET_ACCESS_KEY,
    read from the environment of the storage-init job only), then verify the least-privilege setup: the store rejects
    invalid credentials, the application identity can use objects in the bucket but cannot create buckets."""
    import uuid

    import boto3
    from botocore.config import Config
    from botocore.exceptions import ClientError

    from app.core.config import get_settings

    s = get_settings()
    if s.storage_backend != "s3":
        print("Storage backend is not s3: nothing to prepare")
        return 0
    admin_key, admin_secret = os.environ.get("S3_ADMIN_ACCESS_KEY_ID"), os.environ.get("S3_ADMIN_SECRET_ACCESS_KEY")
    if not admin_key or not admin_secret:
        print("error: S3_ADMIN_ACCESS_KEY_ID and S3_ADMIN_SECRET_ACCESS_KEY are required", file=sys.stderr)
        return 2
    from app.core.config import _looks_like_placeholder

    if s.is_deployed and (_looks_like_placeholder(admin_key) or _looks_like_placeholder(admin_secret)):
        print("error: placeholder values in S3_ADMIN_ACCESS_KEY_ID / S3_ADMIN_SECRET_ACCESS_KEY", file=sys.stderr)
        return 2
    app_key = s.s3_access_key_id.get_secret_value() if s.s3_access_key_id else ""
    if admin_key == app_key:
        print("error: the admin identity must differ from the application identity", file=sys.stderr)
        return 2
    cfg = Config(signature_version="s3v4", s3={"addressing_style": "path"}, retries={"max_attempts": 3})

    def client(key: str, secret: str) -> object:
        return boto3.client(  # type: ignore[call-overload]
            "s3",
            endpoint_url=s.s3_endpoint_url,
            region_name=s.s3_region,
            aws_access_key_id=key,
            aws_secret_access_key=secret,
            config=cfg,
        )

    admin = client(admin_key, admin_secret)
    app = client(app_key, s.s3_secret_access_key.get_secret_value() if s.s3_secret_access_key else "")
    bogus = client("healthmax-auth-probe-invalid", "healthmax-auth-probe-invalid-secret")
    bucket = s.s3_bucket
    try:
        admin.head_bucket(Bucket=bucket)  # type: ignore[attr-defined]
        print(f"Bucket {bucket}: exists")
    except ClientError:
        admin.create_bucket(Bucket=bucket)  # type: ignore[attr-defined]
        print(f"Bucket {bucket}: created")
    warm = f"healthmax-storage-init/{uuid.uuid4().hex}"  # a new bucket allocates volumes on its first write
    admin.put_object(Bucket=bucket, Key=warm, Body=b"ok")  # type: ignore[attr-defined]
    admin.delete_object(Bucket=bucket, Key=warm)  # type: ignore[attr-defined]

    problems: list[str] = []
    try:
        bogus.head_bucket(Bucket=bucket)  # type: ignore[attr-defined]
        problems.append("the object store accepts INVALID credentials (authentication not enforced)")
    except ClientError:
        pass
    probe = f"healthmax-storage-init/{uuid.uuid4().hex}"
    try:
        app.put_object(Bucket=bucket, Key=probe, Body=b"probe")  # type: ignore[attr-defined]
        app.get_object(Bucket=bucket, Key=probe)["Body"].read()  # type: ignore[attr-defined]
        app.delete_object(Bucket=bucket, Key=probe)  # type: ignore[attr-defined]
    except ClientError as exc:
        problems.append(f"the application identity cannot use objects in {bucket} ({exc.response['Error']['Code']})")
    try:
        app.create_bucket(Bucket=f"healthmax-privilege-probe-{uuid.uuid4().hex[:8]}")  # type: ignore[attr-defined]
        problems.append("the application identity can create buckets (it must not)")
    except ClientError:
        pass
    if problems:
        for p in problems:
            print(f"error: {p}", file=sys.stderr)
        return 1
    print("Object store: authentication enforced; application identity limited to object access in the bucket")
    return 0


def _demo_glucose(args: argparse.Namespace) -> int:
    """Write the fictional lab report PDF and add matching simulated readings for one local patient."""
    from pathlib import Path

    from sqlalchemy import select

    from app.core.config import get_settings
    from app.core.local_only import NotLocalDatabaseError, assert_local_database
    from app.models.health import MeasurementSource
    from app.models.user import Role, User
    from app.reports_compare import demo
    from app.services import measurement_service as ms

    s = get_settings()
    try:
        assert_local_database(s.database_url, s.environment)
    except NotLocalDatabaseError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    Path(args.out).write_bytes(demo.report_pdf())
    print(f"Wrote fictional report to {args.out}")
    with get_sessionmaker()() as db:
        patient = db.scalar(select(User).where(User.email == args.email.lower(), User.role == Role.PATIENT))
        if patient is None:
            print("error: no local patient account with that email", file=sys.stderr)
            return 1
        tz = ms.patient_tz(patient).key
        items = [
            {
                "metric_type": "blood_glucose",
                "value": v,
                "unit": "mg/dL",
                "measured_at": at,
                "source": MeasurementSource.SIMULATED,
                "device_id": "demo-simulated-meter",
                "notes": "Simulated demonstration reading",
            }
            for at, v in demo.simulated_readings(tz)
        ]
        rows: list[dict[str, object]] = []
        created, dup = ms._bulk_insert(db, patient, patient, items, rows)  # de-duplicated insert
        ms._notify_readings(db, patient, rows)  # threshold alerts + lab report re-check, as for any new reading
        db.commit()
    print(f"Added {created} simulated readings ({dup} already present) in time zone {tz}.")
    print("Upload the PDF as a private 'medical report', tick 'This is a demo report', then confirm the values.")
    return 0


def _seed_demo(args: argparse.Namespace) -> int:
    """LOCAL ONLY: 20 fictional Synthea-based demo patients and a read-only Demo Host. Safe to run again."""
    from app.core.local_only import NotLocalDatabaseError
    from app.demo_seed.seed import seed

    with get_sessionmaker()() as db:
        try:
            res = seed(db, count=args.count, confirm=not args.leave_unconfirmed)
        except (NotLocalDatabaseError, RuntimeError) as exc:
            print(f"error: {exc}", file=sys.stderr)
            return 2
    print(
        f"Users created: {res.created_users}, reports created: {res.created_reports}, "
        f"simulated readings created: {res.created_readings} (already present: {res.duplicate_readings}), "
        f"host links added: {res.linked}. Reading scenarios: {res.scenarios}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="healthmax")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("create-admin", help="Create an administrator account")
    p.add_argument("--email", required=True)
    p.add_argument("--name", default="Administrator")
    p.set_defaults(func=_create_admin)
    r = sub.add_parser("reindex-documents", help="Re-extract and re-embed documents with the current model")
    r.add_argument("--all", action="store_true", help="Every document, not only those with another model or failed")
    r.set_defaults(func=_reindex)
    pr = sub.add_parser("prepare-runtime", help="Create checkpoint tables and vector indexes (migration step)")
    pr.set_defaults(func=_prepare_runtime)
    ps = sub.add_parser(
        "prepare-storage", help="Create the document bucket (admin identity) and verify least privilege"
    )
    ps.set_defaults(func=_prepare_storage)
    dg = sub.add_parser("demo-glucose", help="LOCAL ONLY: fictional lab report PDF + matching simulated readings")
    dg.add_argument("--email", required=True, help="An existing local patient account")
    dg.add_argument("--out", default="fictional-lab-report-glucose.pdf")
    dg.set_defaults(func=_demo_glucose)
    sd = sub.add_parser("seed-demo", help="LOCAL ONLY: 20 fictional demo patients + read-only Demo Host")
    sd.add_argument("--count", type=int, default=20, choices=range(1, 21), metavar="1-20")
    sd.add_argument("--leave-unconfirmed", action="store_true", help="Leave report values for the patient to confirm")
    sd.set_defaults(func=_seed_demo)
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
