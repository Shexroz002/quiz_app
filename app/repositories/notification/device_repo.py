from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import DeviceToken


class DeviceRepository:
    """The phones that receive a user's pushes."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def save(self, user_id: int, token: str, platform: str, app_version: str | None,
                   at: datetime) -> None:
        """Adds the token, or moves it to this user if another signed in on the phone before."""
        row = (await self.db.execute(select(DeviceToken).where(DeviceToken.token == token))).scalar_one_or_none()
        if row is None:
            self.db.add(DeviceToken(user_id=user_id, token=token, platform=platform,
                                    app_version=app_version, last_seen_at=at))
        else:
            row.user_id, row.platform, row.app_version, row.last_seen_at = user_id, platform, app_version, at
        await self.db.flush()

    async def remove(self, user_id: int, token: str) -> None:
        """Forgets the phone on sign-out; only the owner of the token may."""
        await self.db.execute(delete(DeviceToken).where(DeviceToken.token == token, DeviceToken.user_id == user_id))
