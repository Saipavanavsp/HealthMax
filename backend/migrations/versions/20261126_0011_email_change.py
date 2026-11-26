"""e-mail change: change_email account-token purpose and the pending new address

Revision ID: 0011
Revises: 0010
Create Date: 2026-11-26

The purpose column is a constrained VARCHAR (native_enum=False), so adding a value means replacing its CHECK
constraint. batch_alter_table recreates the table on SQLite and alters it in place on PostgreSQL.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("verify_email", "reset_password")
NEW = (*OLD, "change_email")


def _purpose(values: tuple[str, ...]) -> sa.Enum:
    return sa.Enum(*values, name="account_token_purpose", native_enum=False, create_constraint=True, length=32)


def upgrade() -> None:
    with op.batch_alter_table("account_tokens") as batch:
        batch.alter_column("purpose", existing_type=_purpose(OLD), type_=_purpose(NEW), existing_nullable=False)
        batch.add_column(sa.Column("new_email", sa.String(320), nullable=True))


def downgrade() -> None:
    op.execute(sa.text("DELETE FROM account_tokens WHERE purpose = 'change_email'"))
    with op.batch_alter_table("account_tokens") as batch:
        batch.drop_column("new_email")
        batch.alter_column("purpose", existing_type=_purpose(NEW), type_=_purpose(OLD), existing_nullable=False)
