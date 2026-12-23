from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import BaseModel


class DeviceToken(BaseModel):
    """A phone that may receive push notifications for a user.

    One row per FCM registration token. A token moves to whoever signed in on
    that phone last, and is dropped when FCM says it is no longer valid.
    """

    __tablename__ = "device_tokens"

    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token: Mapped[str] = mapped_column(String(512), unique=True)
    #: "android" or "ios".
    platform: Mapped[str] = mapped_column(String(16))
    app_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
