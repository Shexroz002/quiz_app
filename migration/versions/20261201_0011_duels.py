"""Bellashuv: 1 : 1 duels and their answers.

Two new tables and two new enum types, nothing else. No existing table gains or
loses a column, so quiz sessions, the teacher panel and the Telegram bot are not
affected.

- duels: two players, one subject, the same ordered questions and one clock.
- duel_answers: one row per answered position, per player.

Revision ID: 20261201_0011
Revises: 20261009_0010
Create Date: 2026-12-01
"""

from typing import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision: str = "20261201_0011"
down_revision: str | None = "20261009_0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DUEL_STATUS = ("active", "finished", "cancelled")
DUEL_END_REASON = ("completed", "timeout", "abandoned", "interrupted")


def _timestamps() -> list[sa.Column]:
    return [
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
    ]


def upgrade() -> None:
    duel_status = postgresql.ENUM(*DUEL_STATUS, name="duel_status", create_type=False)
    duel_end_reason = postgresql.ENUM(*DUEL_END_REASON, name="duel_end_reason", create_type=False)
    bind = op.get_bind()
    duel_status.create(bind, checkfirst=True)
    duel_end_reason.create(bind, checkfirst=True)

    op.create_table(
        "duels",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("subject", sa.String(255), nullable=False),
        sa.Column("status", duel_status, nullable=False),
        sa.Column("player_a_id", sa.Integer(), nullable=False),
        sa.Column("player_b_id", sa.Integer(), nullable=False),
        sa.Column("question_ids", postgresql.JSONB(), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("end_reason", duel_end_reason, nullable=True),
        sa.Column("winner_id", sa.Integer(), nullable=True),
        sa.Column("a_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("b_score", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("a_best_streak", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("b_best_streak", sa.Integer(), nullable=False, server_default="0"),
        *_timestamps(),
        sa.ForeignKeyConstraint(["player_a_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["player_b_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["winner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.CheckConstraint("player_a_id <> player_b_id", name="ck_duels_two_players"),
    )
    op.create_index("ix_duels_subject", "duels", ["subject"])
    op.create_index("ix_duels_created_at", "duels", ["created_at"])
    op.create_index("ix_duels_updated_at", "duels", ["updated_at"])
    op.create_index("ix_duels_player_a_finished", "duels", ["player_a_id", "finished_at"])
    op.create_index("ix_duels_player_b_finished", "duels", ["player_b_id", "finished_at"])
    op.create_index("ix_duels_status_ends", "duels", ["status", "ends_at"])

    op.create_table(
        "duel_answers",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("duel_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("question_id", sa.Integer(), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("selected_option", sa.String(5), nullable=False),
        sa.Column("is_correct", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=False),
        *_timestamps(),
        sa.ForeignKeyConstraint(["duel_id"], ["duels.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["question_id"], ["questions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("duel_id", "user_id", "position", name="uq_duel_answers_position"),
    )
    op.create_index("ix_duel_answers_duel_id", "duel_answers", ["duel_id"])
    op.create_index("ix_duel_answers_user_question", "duel_answers", ["user_id", "question_id"])
    op.create_index("ix_duel_answers_created_at", "duel_answers", ["created_at"])
    op.create_index("ix_duel_answers_updated_at", "duel_answers", ["updated_at"])


def downgrade() -> None:
    op.drop_table("duel_answers")
    op.drop_table("duels")
    bind = op.get_bind()
    for name in ("duel_end_reason", "duel_status"):
        postgresql.ENUM(name=name).drop(bind, checkfirst=True)
