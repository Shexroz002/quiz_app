"""Recording where each `/start` came from.

Writes are deliberately best-effort: a person pressing `/start` must never see
an error because a counter could not be written. Every function here swallows
its failures and logs them, so a broken index or a full disk costs a statistic
rather than a sign-up.
"""

import logging

from sqlalchemy import select, update

from app.bot.models import TelegramStartHit
from app.bot.utils.start_source import normalize_start_source
from app.core.database.base import AsyncSessionLocal

logger = logging.getLogger(__name__)

#: How many of a person's own unattached presses get credited once they
#: register. More than one because a link is often opened, abandoned and opened
#: again before the phone number is sent; bounded so a stranger who pressed
#: /start fifty times does not rewrite half the table on registering.
BACKFILL_LIMIT = 10


async def record_start(
    *, telegram_id: int, payload: str | None, is_new_user: bool, user_id: int | None = None
) -> str:
    """Count one `/start` and return the label it was counted under.

    The label is returned even when the write fails, because the caller needs
    it to attribute the registration that may follow.
    """
    source = normalize_start_source(payload)
    try:
        async with AsyncSessionLocal() as db:
            db.add(
                TelegramStartHit(
                    source=source,
                    telegram_id=telegram_id,
                    user_id=user_id,
                    is_new_user=is_new_user,
                )
            )
            await db.commit()
    except Exception:
        logger.exception("Could not record /start from %s", telegram_id)
    return source


async def attach_user_to_hits(*, telegram_id: int, user_id: int) -> None:
    """Point this person's recent unattached presses at their new account.

    Without this the hit rows that matter most -- the ones that led to a
    sign-up -- would stay anonymous, and a campaign's presses could never be
    joined to the accounts they produced.
    """
    try:
        async with AsyncSessionLocal() as db:
            recent = await db.execute(
                select(TelegramStartHit.id)
                .where(
                    TelegramStartHit.telegram_id == telegram_id,
                    TelegramStartHit.user_id.is_(None),
                )
                .order_by(TelegramStartHit.id.desc())
                .limit(BACKFILL_LIMIT)
            )
            ids = list(recent.scalars())
            if not ids:
                return
            await db.execute(
                update(TelegramStartHit)
                .where(TelegramStartHit.id.in_(ids))
                .values(user_id=user_id)
            )
            await db.commit()
    except Exception:
        logger.exception("Could not attach /start hits to user %s", user_id)
