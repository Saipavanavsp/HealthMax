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
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
