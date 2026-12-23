from typing import Literal

from fastapi import APIRouter, Depends, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.common.auth.dependencies.current_user import get_current_user
from app.core.database.base import get_db
from app.models import User
from app.repositories.notification.device_repo import DeviceRepository
from app.utils.datetime import utc_now

devices_router = APIRouter(prefix="/devices", tags=["Push"])


class DeviceIn(BaseModel):
    """A phone's FCM registration token."""

    token: str = Field(min_length=20, max_length=512)
    platform: Literal["android", "ios"]
    app_version: str | None = Field(default=None, max_length=32)


class DeviceOut(BaseModel):
    token: str = Field(min_length=20, max_length=512)


@devices_router.post("/", status_code=status.HTTP_204_NO_CONTENT)
async def register_device(body: DeviceIn, current_user: User = Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """Sent after sign-in and whenever FCM hands the app a new token."""
    await DeviceRepository(db).save(current_user.id, body.token, body.platform, body.app_version, utc_now())
    await db.commit()


@devices_router.post("/remove/", status_code=status.HTTP_204_NO_CONTENT)
async def remove_device(body: DeviceOut, current_user: User = Depends(get_current_user),
                        db: AsyncSession = Depends(get_db)):
    """Sent on sign-out, so the next account on the phone does not get these pushes.

    A POST with a body rather than DELETE /{token}: the token stays out of access logs.
    """
    await DeviceRepository(db).remove(current_user.id, body.token)
    await db.commit()
