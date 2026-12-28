from datetime import datetime

from sqlalchemy import BigInteger, Boolean, DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class TelegramQuizRoom(BaseModel):
    __tablename__ = "telegram_quiz_rooms"
    __table_args__ = (UniqueConstraint("chat_id", "message_id", name="uq_telegram_room_message"),)

    session_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_sessions.id", ondelete="CASCADE"), unique=True
    )
    chat_id: Mapped[int] = mapped_column(BigInteger)
    message_id: Mapped[int] = mapped_column(BigInteger)
    bot_username: Mapped[str] = mapped_column(String(64))
    published_revision: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leaderboard_delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TelegramChannel(BaseModel):
    """A channel or group an admin has already proved they can publish to.

    Only a convenience: the rights are re-checked on every publish, so a stale
    row can never let anyone post. It exists so the chat is chosen from a list
    instead of being hunted for before every quiz.
    """

    __tablename__ = "telegram_channels"
    __table_args__ = (UniqueConstraint("user_id", "chat_id", name="uq_telegram_channel_owner"),)

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    chat_id: Mapped[int] = mapped_column(BigInteger)
    title: Mapped[str] = mapped_column(String(255))
    #: "channel" or "group" -- which list the row belongs to.
    kind: Mapped[str] = mapped_column(String(16), server_default="channel")


class TelegramSinglePlayerResultDelivery(BaseModel):
    __tablename__ = "telegram_single_player_result_deliveries"

    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_attempts.id", ondelete="CASCADE"), unique=True
    )
    session_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    chat_id: Mapped[int] = mapped_column(BigInteger)
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


class TelegramRoomAnalysisDelivery(BaseModel):
    """Private-chat outbox for one room participant's personal analysis message."""

    __tablename__ = "telegram_room_analysis_deliveries"

    attempt_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_attempts.id", ondelete="CASCADE"), unique=True
    )
    session_id: Mapped[int] = mapped_column(
        ForeignKey("quiz_sessions.id", ondelete="CASCADE"), index=True
    )
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    chat_id: Mapped[int] = mapped_column(BigInteger)
    delivered_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )


class TelegramStartHit(BaseModel):
    """One `/start`, and the label it is counted under.

    A row per press rather than per person on purpose: the same link is often
    opened twice, and an ad is judged on how many of the presses it bought
    turned into an account. `users.start_source` answers "where did this person
    come from"; this table answers "how many opened the link and how many
    stayed".

    Nothing here is personal beyond the Telegram id that every bot update
    already carries, and the row survives the account being deleted so the
    counts for a past campaign stay correct.
    """

    __tablename__ = "telegram_start_hits"

    #: Normalized by `normalize_start_source`, never the raw payload: an
    #: untrusted string is validated before it is stored, and room/challenge
    #: links collapse into one bucket each instead of one row per code.
    source: Mapped[str] = mapped_column(String(64), index=True)
    telegram_id: Mapped[int] = mapped_column(BigInteger, index=True)
    #: NULL while the person is still a stranger -- they pressed /start but have
    #: not finished registering, or never will. Set once they do.
    user_id: Mapped[int | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True
    )
    #: False when the press came from someone the bot already knew, so returning
    #: users are not counted as new sign-ups for the campaign.
    is_new_user: Mapped[bool] = mapped_column(Boolean, server_default="false")
