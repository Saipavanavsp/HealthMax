"""Erase synthetic test accounts from the development database (Phase 7, Stage 10).

    python -m app.security.cleanup_test_accounts            # dry run: what would be erased
    python -m app.security.cleanup_test_accounts --execute  # erase

Uses the normal account-erasure path (``user_service.delete_account``), including its password check: an account
is erased only if one of the known passwords of the synthetic test suites opens it. Accounts it cannot open are
listed and left alone (no bypass). Only active ``@example.org`` accounts are considered; administrators are never
touched. Needs DATABASE_URL, JWT_SECRET_KEY and the S3_* settings of the stack (private documents are deleted too).
"""

from __future__ import annotations

import argparse
from collections import Counter

from sqlalchemy import select

from app.core.security import verify_password
from app.db.session import get_sessionmaker
from app.models.user import Role, User
from app.services.context import RequestContext

# Passwords of the synthetic accounts created by the test suites and tools in this repository.
TEST_PASSWORDS = (
    "Correct-Horse-42",  # Playwright suites
    "Probe-Password-123!x",  # live_probe
    "Redteam-Password-123!",  # ai_redteam
    "Recovery-Drill-Pass-123!",  # recovery_drill
    "Load-Test-Password-123!",  # load_seed
    "Smoke-Test-Password-123!",  # smoke checks
)


def _prefix(email: str) -> str:
    local = email.split("@", 1)[0]
    return local.rstrip("0123456789-_.abcdef") or local


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--execute", action="store_true")
    a = ap.parse_args()
    ctx = RequestContext(request_id="stage10-cleanup")
    erased: Counter[str] = Counter()
    unknown: list[str] = []
    with get_sessionmaker()() as db:
        users = db.scalars(
            select(User).where(User.email.like("%@example.org"), User.is_active.is_(True), User.role != Role.ADMIN)
        ).all()
        for u in users:
            pw = next((p for p in TEST_PASSWORDS if verify_password(p, u.hashed_password)), None)
            if pw is None:
                unknown.append(u.email)
                continue
            erased[_prefix(u.email)] += 1  # before erasure anonymises the address
            if a.execute:
                from app.services import user_service

                user_service.delete_account(db, u, pw, ctx)
    verb = "erased" if a.execute else "would erase"
    print(f"{verb} {sum(erased.values())} synthetic accounts: {dict(erased.most_common())}")
    print(f"left untouched (password not a known test password): {len(unknown)} {sorted(unknown)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
