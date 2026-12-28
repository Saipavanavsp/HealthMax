"""linked devices: per-device keys that can only add readings for their owner (only the key hash is stored)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-28

Additive only: one new table. Downgrade drops it (readings the devices sent stay; they are ordinary
device-source measurements).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "linked_devices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=80), nullable=False),
        sa.Column("key_prefix", sa.String(length=16), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("last_sync_at", TZ, nullable=True),
        sa.Column("last_sync_count", sa.Integer(), nullable=True),
        sa.Column("revoked_at", TZ, nullable=True),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("key_hash", name="uq_linked_devices_key_hash"),
    )
    op.create_index("ix_linked_devices_patient_id", "linked_devices", ["patient_id"])


def downgrade() -> None:
    op.drop_index("ix_linked_devices_patient_id", table_name="linked_devices")
    op.drop_table("linked_devices")
