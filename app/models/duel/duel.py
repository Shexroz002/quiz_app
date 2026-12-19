import enum
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class DuelStatus(str, enum.Enum):
    """Where a Bellashuv is in its life."""

    #: Matched: counting down, then playing.
    active = "active"
    finished = "finished"
    #: Somebody left during the countdown; counted for nobody.
    cancelled = "cancelled"


class DuelEndReason(str, enum.Enum):
    """Why a finished duel ended."""

    #: Both answered all the questions.
    completed = "completed"
    #: The clock ran out.
    timeout = "timeout"
    #: One player finished while the other had been away past the grace period.
    abandoned = "abandoned"
    #: The server restarted mid-duel; scored from the answers that were saved.
    interrupted = "interrupted"


class Duel(BaseModel):
    """One Bellashuv between two students: the same questions, one clock.

    Separate from quiz sessions on purpose: a duel has no host, no join code and
    no quiz of its own, and nothing in the session, teacher or Telegram code
    reads this table.
    """

    __tablename__ = "duels"
    __table_args__ = (
        CheckConstraint("player_a_id <> player_b_id", name="ck_duels_two_players"),
        Index("ix_duels_player_a_finished", "player_a_id", "finished_at"),
        Index("ix_duels_player_b_finished", "player_b_id", "finished_at"),
        Index("ix_duels_status_ends", "status", "ends_at"),
    )

    #: Lower-cased, trimmed subject name; the queue a duel came from.
    subject: Mapped[str] = mapped_column(String(255), index=True)
    status: Mapped[DuelStatus] = mapped_column(Enum(DuelStatus, name="duel_status"), default=DuelStatus.active)

    player_a_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    player_b_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))

    #: The questions in the order both players get them.
    question_ids: Mapped[list[int]] = mapped_column(JSONB)

    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    end_reason: Mapped[DuelEndReason | None] = mapped_column(
        Enum(DuelEndReason, name="duel_end_reason"), nullable=True
    )
    #: Null for a draw, a cancellation or a duel still being played.
    winner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    a_score: Mapped[int] = mapped_column(Integer, default=0)
    b_score: Mapped[int] = mapped_column(Integer, default=0)
    #: Longest run of correct answers in a row, per player.
    a_best_streak: Mapped[int] = mapped_column(Integer, default=0)
    b_best_streak: Mapped[int] = mapped_column(Integer, default=0)


class DuelAnswer(BaseModel):
    """One answer in a duel. Questions come strictly in order, so one per position."""

    __tablename__ = "duel_answers"
    __table_args__ = (
        UniqueConstraint("duel_id", "user_id", "position", name="uq_duel_answers_position"),
        Index("ix_duel_answers_user_question", "user_id", "question_id"),
    )

    duel_id: Mapped[int] = mapped_column(ForeignKey("duels.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    question_id: Mapped[int] = mapped_column(ForeignKey("questions.id", ondelete="CASCADE"))
    #: 1-based place of the question in the duel.
    position: Mapped[int] = mapped_column(Integer)
    selected_option: Mapped[str] = mapped_column(String(5))
    is_correct: Mapped[bool] = mapped_column(default=False)
    answered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
