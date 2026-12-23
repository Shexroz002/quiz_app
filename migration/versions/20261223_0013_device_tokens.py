"""Push notifications: the phones each user receives them on.

One new table, nothing else changes. A token is unique: when another account
signs in on the same phone, the row moves to that account.

Revision ID: 20261223_0013
Revises: 20261223_0012
Create Date: 2026-12-23
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20261223_0013"
down_revision: str | None = "20261223_0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "device_tokens",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(512), nullable=False, unique=True),
        sa.Column("platform", sa.String(16), nullable=False),
        sa.Column("app_version", sa.String(32), nullable=True),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    )
    op.create_index("ix_device_tokens_user_id", "device_tokens", ["user_id"])
    op.create_index("ix_device_tokens_created_at", "device_tokens", ["created_at"])
    op.create_index("ix_device_tokens_updated_at", "device_tokens", ["updated_at"])


def downgrade() -> None:
    op.drop_table("device_tokens")
