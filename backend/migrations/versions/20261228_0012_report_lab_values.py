"""lab report review: values read from medical reports, their confirmation, and the report_comparison notification

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-28

Additive only: two new tables and one new notification kind. The notification kind column is a constrained
VARCHAR (native_enum=False), so adding a value replaces its CHECK constraint (as in 0011).
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0012"
down_revision: str | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TZ = sa.DateTime(timezone=True)
OLD_KINDS = (
    "threshold",
    "fall_like_event",
    "unusual_change",
    "approval_requested",
    "approval_decided",
    "report_shared",
    "document_processed",
    "system",
)
NEW_KINDS = (*OLD_KINDS, "report_comparison")


def _kind(values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name="notification_kind", native_enum=False, create_constraint=True, length=32)


def upgrade() -> None:
    op.create_table(
        "report_reviews",
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column(
            "status",
            sa.Enum(
                "needs_review",
                "confirmed",
                name="report_review_status",
                native_enum=False,
                create_constraint=True,
                length=32,
            ),
            nullable=False,
        ),
        sa.Column("is_demo", sa.Boolean(), nullable=False),
        sa.Column("collected_at_extracted", TZ),
        sa.Column("collected_at_text", sa.String(120)),
        sa.Column("collected_at", TZ),
        sa.Column("extraction_note", sa.String(300)),
        sa.Column("confirmed_by_id", sa.Uuid()),
        sa.Column("confirmed_at", TZ),
        sa.Column("notified_signature", sa.String(64)),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["confirmed_by_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("document_id"),
    )
    op.create_index("ix_report_reviews_patient_id", "report_reviews", ["patient_id"])
    op.create_table(
        "report_lab_values",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=False),
        sa.Column("patient_id", sa.Uuid(), nullable=False),
        sa.Column("test_key", sa.String(40), nullable=False),
        sa.Column("extracted_value", sa.Float()),
        sa.Column("extracted_unit", sa.String(24)),
        sa.Column("reference_range", sa.String(80)),
        sa.Column("source_page", sa.Integer()),
        sa.Column("note", sa.String(200)),
        sa.Column("value", sa.Float()),
        sa.Column("unit", sa.String(24)),
        sa.Column("measured_at", TZ),
        sa.Column("created_at", TZ, nullable=False),
        sa.Column("updated_at", TZ, nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["report_reviews.document_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["patient_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("document_id", "test_key", name="uq_report_lab_values_doc_test"),
    )
    op.create_index("ix_report_lab_values_document_id", "report_lab_values", ["document_id"])
    op.create_index("ix_report_lab_values_patient_id", "report_lab_values", ["patient_id"])
    with op.batch_alter_table("notifications") as batch:
        batch.alter_column("kind", existing_type=_kind(OLD_KINDS), type_=_kind(NEW_KINDS), existing_nullable=False)


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM notifications WHERE kind = 'report_comparison'"))
    with op.batch_alter_table("notifications") as batch:
        batch.alter_column("kind", existing_type=_kind(NEW_KINDS), type_=_kind(OLD_KINDS), existing_nullable=False)
    op.drop_index("ix_report_lab_values_patient_id", table_name="report_lab_values")
    op.drop_index("ix_report_lab_values_document_id", table_name="report_lab_values")
    op.drop_table("report_lab_values")
    op.drop_index("ix_report_reviews_patient_id", table_name="report_reviews")
    op.drop_table("report_reviews")
