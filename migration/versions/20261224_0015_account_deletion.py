"""Account deletion: one timestamp on users.

``users.deleted_at`` marks an account the person deleted. The row is kept so
their attempts, quizzes and group results keep their foreign keys; everything
that identifies the person is cleared at deletion time instead.

Additive: every existing row is a live account (NULL), and no query changes
meaning until it filters on the column.

Revision ID: 20261224_0015
Revises: 20261224_0014
Create Date: 2026-12-24
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20261224_0015"
down_revision: str | None = "20261224_0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_users_deleted_at", "users", ["deleted_at"])


def downgrade() -> None:
    op.drop_index("ix_users_deleted_at", table_name="users")
    op.drop_column("users", "deleted_at")
