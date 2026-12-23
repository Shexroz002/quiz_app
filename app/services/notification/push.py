"""Push notifications through Firebase Cloud Messaging.

Every notification still goes to the database and over the socket as before;
this adds a third way out, for a phone where the app is closed. The app hides
a push that arrives while it is open, because the socket already showed it.

Sent from a Celery task so no request waits on Google. Off entirely while
``FIREBASE_CREDENTIALS_FILE`` is unset, so environments without a Firebase
project behave exactly as before.
"""

import asyncio
import json
import logging
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import httpx
from sqlalchemy import delete, select

from app.core.celery_app import celery_app
from app.core.config import settings
from app.core.database.base import CeleryAsyncSessionLocal
from app.models import DeviceToken, Notification, NotificationType
from app.utils.datetime import utc_now

logger = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"
#: The Android channel the app creates; the name the student sees in settings.
CHANNEL_ID = "edunova"

#: Worth nothing a few hours later: dropped, not delayed, in the quiet hours.
TIME_BOUND = frozenset({NotificationType.TEST_INVITE})


def content(notification: Notification) -> tuple[str, str] | None:
    """The push's title and body, in Uzbek; None for kinds that are never pushed.

    Stored titles are not always fit for a lock screen (a competition result is
    saved in English), so each kind gets its own wording here.
    """
    kind, message, payload = notification.type, notification.message, notification.payload or {}
    if kind == NotificationType.TEST_INVITE:
        return "Musobaqaga taklif", message
    if kind == NotificationType.FRIEND_REQUEST:
        return "Yangi do‘st", message
    if kind == NotificationType.FRIEND_ACCEPTED:
        return "Do‘stlik qabul qilindi", message
    if kind == NotificationType.TEST_REMINDER:
        return notification.title, message
    if kind == NotificationType.TEACHER_MESSAGE:
        return "O‘qituvchidan xabar", message
    if kind == NotificationType.COMPETITION_RESULT:
        title = payload.get("quiz_title") or "Musobaqa"
        rank, score, total = payload.get("rank"), payload.get("score"), payload.get("total_questions")
        body = f"“{title}”"
        if rank:
            body += f" — {rank}-o‘rin"
        if score is not None and total:
            body += f", {score}/{total}"
        return "Musobaqa natijasi", body
    return None


def _clock(text: str) -> time:
    hours, minutes = text.split(":")
    return time(int(hours), int(minutes))


def send_at(now: datetime, quiet_start: str, quiet_end: str, zone: str) -> datetime | None:
    """When a push created at ``now`` may go out: None for right away.

    Between ``quiet_start`` and ``quiet_end`` (local time, crossing midnight)
    it waits for the morning.
    """
    tz = ZoneInfo(zone)
    local = now.astimezone(tz)
    start, end = _clock(quiet_start), _clock(quiet_end)
    t = local.time()
    quiet = (t >= start or t < end) if start > end else (start <= t < end)
    if not quiet:
        return None
    morning = local.replace(hour=end.hour, minute=end.minute, second=0, microsecond=0)
    if t >= end:
        morning += timedelta(days=1)
    return morning.astimezone(ZoneInfo("UTC"))


def data_of(notification: Notification) -> dict[str, str]:
    """What the app needs to open the right page; FCM data values are strings."""
    return {
        "notification_id": str(notification.id),
        "type": notification.type.value,
        "action_type": notification.action_type.value,
        "payload": json.dumps(notification.payload or {}, ensure_ascii=False, default=str),
    }


def queue_push(notification: Notification) -> None:
    """Schedules the push for a saved notification. Never raises: a push is extra."""
    try:
        if not settings.FIREBASE_CREDENTIALS_FILE or content(notification) is None:
            return
        at = send_at(utc_now(), settings.PUSH_QUIET_START, settings.PUSH_QUIET_END, settings.APP_TIME_ZONE)
        if at is not None and notification.type in TIME_BOUND:
            return
        send_push.apply_async(args=[notification.id], eta=at)
    except Exception:
        logger.exception("push: could not queue notification %s", getattr(notification, "id", None))


class FcmClient:
    """Sends through the FCM HTTP v1 API with the project's service account."""

    def __init__(self, credentials_file: str):
        from google.oauth2 import service_account

        self._credentials = service_account.Credentials.from_service_account_file(
            credentials_file, scopes=[FCM_SCOPE])
        self._url = f"https://fcm.googleapis.com/v1/projects/{self._credentials.project_id}/messages:send"

    async def _token(self) -> str:
        if not self._credentials.valid:
            from google.auth.transport.requests import Request

            await asyncio.to_thread(self._credentials.refresh, Request())
        return self._credentials.token

    async def send(self, http: httpx.AsyncClient, token: str, title: str, body: str,
                   data: dict[str, str]) -> bool:
        """True when sent; False when FCM says the token is dead."""
        message = {
            "token": token,
            "notification": {"title": title, "body": body},
            "data": data,
            "android": {"priority": "HIGH", "notification": {"channel_id": CHANNEL_ID}},
        }
        response = await http.post(self._url, json={"message": message},
                                   headers={"Authorization": f"Bearer {await self._token()}"})
        if response.status_code == 200:
            return True
        detail = response.text
        if response.status_code == 404 or "UNREGISTERED" in detail or "registration-token-not-registered" in detail:
            return False
        logger.warning("push: FCM answered %s: %s", response.status_code, detail[:300])
        return True


_client: FcmClient | None = None


def _fcm() -> FcmClient:
    global _client
    if _client is None:
        _client = FcmClient(settings.FIREBASE_CREDENTIALS_FILE)
    return _client


async def _push(notification_id: int) -> int:
    async with CeleryAsyncSessionLocal() as db:
        notification = await db.get(Notification, notification_id)
        if notification is None or notification.is_deleted or notification.is_read:
            return 0
        text = content(notification)
        if text is None:
            return 0
        tokens = list((await db.execute(
            select(DeviceToken.token).where(DeviceToken.user_id == notification.recipient_id)
        )).scalars().all())
        if not tokens:
            return 0
        client, data, sent, dead = _fcm(), data_of(notification), 0, []
        async with httpx.AsyncClient(timeout=15) as http:
            for token in tokens:
                if await client.send(http, token, text[0], text[1], data):
                    sent += 1
                else:
                    dead.append(token)
        if dead:
            await db.execute(delete(DeviceToken).where(DeviceToken.token.in_(dead)))
            await db.commit()
        return sent


@celery_app.task(bind=True, name="notification.push", queue="celery", max_retries=2, default_retry_delay=60)
def send_push(self, notification_id: int) -> int:
    """Delivers one notification to every phone of its recipient."""
    try:
        return asyncio.run(_push(notification_id))
    except Exception as exc:
        logger.exception("push: notification %s failed", notification_id)
        raise self.retry(exc=exc)
