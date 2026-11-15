"""Create synthetic load-test patients and sign them in (Phase 7 performance testing).

    DATABASE_URL=... JWT_SECRET_KEY=<same as the running API> \
        python -m app.security.load_seed --users 50 --out app/security/results/load-tokens.json

Accounts are ``load-<n>@example.org`` with AI consent and 30 days of simulated readings. Sign-in goes through the
auth service directly (not the rate-limited HTTP endpoint), so seeding 50 users does not trip the login limit; the
login endpoint itself is measured separately. Access tokens live 15 minutes, so seed right before a run.
``--cleanup`` deletes the accounts afterwards (through account erasure).
"""

from __future__ import annotations

import argparse
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import ConflictError
from app.db.session import get_sessionmaker
from app.models.user import User
from app.schemas.auth import RegisterRequest
from app.services import auth_service, measurement_service
from app.services.context import RequestContext

PASSWORD = "Load-Test-Password-123!"


def _library_document(db: Session, api: str, ctx: RequestContext) -> None:
    """One fictional library PDF so document questions exercise retrieval and the LLM (uploaded through the API,
    so the running stack processes it with its own embedding model)."""
    import httpx

    from app.models.documents import Document, Visibility
    from app.tests.pdf_fixtures import make_pdf

    if db.scalar(
        select(Document.id).where(
            Document.title == "Load test library document", Document.visibility == Visibility.LIBRARY
        )
    ):
        return
    email = "load-admin@example.org"
    if auth_service.get_user_by_email(db, email) is None:
        auth_service.create_admin(db, email=email, password=PASSWORD, full_name="Load Admin")
    tok = auth_service.login(db, email, PASSWORD, ctx).access_token
    r = httpx.post(
        f"{api}/api/v1/documents/upload",
        headers={"Authorization": f"Bearer {tok}"},
        timeout=60,
        files={"file": ("zentara.pdf", make_pdf(), "application/pdf")},
        data={"title": "Load test library document", "category": "guideline", "visibility": "library"},
    )
    print("library document upload:", r.status_code)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--users", type=int, default=50)
    ap.add_argument("--out", default="app/security/results/load-tokens.json")
    ap.add_argument("--cleanup", action="store_true")
    ap.add_argument("--api", default=None, help="if set, upload one shared library PDF through this API (once)")
    a = ap.parse_args()
    ctx = RequestContext(request_id="load-seed")
    with get_sessionmaker()() as db:
        if a.cleanup:
            from app.models.documents import Document, DocumentStatus, Visibility
            from app.services import document_service, user_service

            # The shared library PDF outlives its uploader's account (library documents are not personal data),
            # so remove it explicitly: file, pages, chunks and vectors (needs the S3_* settings of the stack).
            for doc in db.scalars(
                select(Document).where(
                    Document.title == "Load test library document",
                    Document.visibility == Visibility.LIBRARY,
                    Document.status != DocumentStatus.DELETED,
                )
            ):
                doc.status = DocumentStatus.DELETING
                db.commit()
                document_service.finish_deletion(doc.id)
                print("deleted library document", doc.id)
            n = 0
            for u in db.scalars(select(User).where(User.email.like("load-%@example.org"))):
                user_service.delete_account(db, u, PASSWORD, ctx)
                n += 1
            print(f"deleted {n} load-test accounts")
            return 0
        tokens = []
        for i in range(a.users):
            email = f"load-{i}@example.org"
            user = auth_service.get_user_by_email(db, email)
            if user is None:
                try:
                    user = auth_service.register_user(
                        db,
                        RegisterRequest(email=email, password=PASSWORD, full_name=f"Load User {i}", role="patient"),
                        ctx,
                    )
                except ConflictError:
                    user = auth_service.get_user_by_email(db, email)
            if user is None:
                raise SystemExit(f"could not create {email}")
            if user.patient_profile is not None and not user.patient_profile.consent_ai_processing:
                user.patient_profile.consent_ai_processing = True
                db.commit()
                measurement_service.simulate(db, user, 30, 100 + i, ctx)
            t = auth_service.login(db, email, PASSWORD, ctx)
            tokens.append({"email": email, "user_id": str(user.id), "access_token": t.access_token})
        if a.api:
            _library_document(db, a.api, ctx)
    with open(a.out, "w") as f:
        json.dump(tokens, f)
    print(f"{len(tokens)} users ready -> {a.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
