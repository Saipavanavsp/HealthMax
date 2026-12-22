"""work leases for agent runs and document jobs (P7-19 / P7-23)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-25
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    for table in ("agent_runs", "documents"):
        op.add_column(table, sa.Column("lease_owner", sa.String(96), nullable=True))
        op.add_column(table, sa.Column("lease_expires_at", TZ, nullable=True))


def downgrade() -> None:
    for table in ("documents", "agent_runs"):
        op.drop_column(table, "lease_expires_at")
        op.drop_column(table, "lease_owner")
