"""Where a bot user came from: `users.start_source` and `telegram_start_hits`.

The bot understood only two `?start=` payloads -- a room code and a private
challenge -- and discarded the rest, so nothing recorded which link a person
arrived through. That makes an ad budget unmeasurable: money goes out and
nothing comes back but a total.

Two pieces, because they answer different questions. `users.start_source` is
first-touch attribution, written once at registration: which link introduced
this person. `telegram_start_hits` is one row per `/start`, so the presses a
campaign bought can be compared against the accounts it produced.

Additive: every existing user keeps NULL (they signed up before the column
existed and their origin is genuinely unknown), and no query changes meaning
until it reads the column.

Revision ID: 20261228_0016
Revises: 20261224_0015
Create Date: 2026-12-28
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = "20261228_0016"
down_revision: str | None = "20261224_0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("users", sa.Column("start_source", sa.String(length=64), nullable=True))
    op.create_index("ix_users_start_source", "users", ["start_source"])

    op.create_table(
        "telegram_start_hits",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("source", sa.String(length=64), nullable=False),
        sa.Column("telegram_id", sa.BigInteger(), nullable=False),
        # SET NULL rather than CASCADE: a deleted account must not erase the
        # record that a campaign once brought someone in.
        sa.Column("user_id", sa.Integer(), nullable=True),
        sa.Column(
            "is_new_user", sa.Boolean(), server_default=sa.text("false"), nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_telegram_start_hits_source", "telegram_start_hits", ["source"])
    op.create_index(
        "ix_telegram_start_hits_telegram_id", "telegram_start_hits", ["telegram_id"]
    )
    op.create_index("ix_telegram_start_hits_user_id", "telegram_start_hits", ["user_id"])
    op.create_index(
        "ix_telegram_start_hits_created_at", "telegram_start_hits", ["created_at"]
    )
    op.create_index(
        "ix_telegram_start_hits_updated_at", "telegram_start_hits", ["updated_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_telegram_start_hits_updated_at", table_name="telegram_start_hits")
    op.drop_index("ix_telegram_start_hits_created_at", table_name="telegram_start_hits")
    op.drop_index("ix_telegram_start_hits_user_id", table_name="telegram_start_hits")
    op.drop_index("ix_telegram_start_hits_telegram_id", table_name="telegram_start_hits")
    op.drop_index("ix_telegram_start_hits_source", table_name="telegram_start_hits")
    op.drop_table("telegram_start_hits")

    op.drop_index("ix_users_start_source", table_name="users")
    op.drop_column("users", "start_source")
