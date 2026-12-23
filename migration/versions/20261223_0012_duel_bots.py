"""Bellashuv bots: one flag on users.

``users.is_bot`` marks the stand-in accounts the duel hub plays when a student
waits alone too long. Additive: every existing row is a person (false), and no
query changes meaning until it filters on the flag.

Revision ID: 20261223_0012
Revises: 20261201_0011
Create Date: 2026-12-23
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20261223_0012"
down_revision: str | None = "20261201_0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("is_bot", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("users", "is_bot")
