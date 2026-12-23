import secrets
from dataclasses import dataclass
from datetime import datetime

from app.core.config import settings
from app.core.database.base import AsyncSessionLocal
from app.models.duel import DuelEndReason
from app.repositories.duel.duel_repo import DuelRepository
from app.schemas.quiz.question import BASE_URL
from app.core.security.password_hash import hash_password
from app.services.duel import bots, rules


@dataclass
class StartedDuel:
    """A duel row just written, with the questions it will be played on."""

    id: int
    #: What the players see: no keys.
    questions: list[dict]
    #: question id -> correct option label. Stays on the server.
    keys: dict[int, str]


def _image(url: str) -> str:
    return url if url.startswith("http") else f"{BASE_URL}/{url}"


class DuelStore:
    """Short transactions for the live hub; every call commits on its own.

    The hub lives outside any request, so it cannot borrow ``get_db``; this
    opens a session per step the way the WebSocket handlers already do.
    """

    def __init__(self, session_factory=AsyncSessionLocal):
        self._session = session_factory

    async def pool_size(self, subject: str) -> int:
        async with self._session() as db:
            return (await DuelRepository(db).pool_sizes()).get(subject, 0)

    async def recent_opponents(self, user_id: int, limit: int) -> list[int]:
        async with self._session() as db:
            return await DuelRepository(db).recent_opponents(user_id, limit)

    async def head_to_head(self, a_id: int, b_id: int) -> tuple[int, int]:
        async with self._session() as db:
            return await DuelRepository(db).head_to_head(a_id, b_id)

    async def best_streak(self, user_id: int, exclude_duel_id: int) -> int:
        async with self._session() as db:
            return await DuelRepository(db).best_streak(user_id, exclude_duel_id)

    async def player_cards(self, ids: list[int]) -> dict[int, dict]:
        """Public facts about the players: name, photo, school, record."""
        async with self._session() as db:
            repo = DuelRepository(db)
            users = await repo.users(ids)
            cards = {}
            for user_id, user in users.items():
                games, wins = await repo.totals(user_id)
                cards[user_id] = {
                    "user_id": user_id,
                    "first_name": user.first_name,
                    "last_name": user.last_name,
                    "username": user.username,
                    "profile_image": _image(user.profile_image) if user.profile_image else None,
                    "school_name": user.school_name,
                    "education_level": user.education_level.value if user.education_level else None,
                    "games": games,
                    "wins": wins,
                }
            return cards

    async def bot_ids(self, count: int) -> list[int]:
        """The stand-in accounts, creating any of the first ``count`` still missing.

        Each gets a random password nobody knows, and login refuses bots anyway.
        """
        async with self._session() as db:
            repo = DuelRepository(db)
            have = await repo.bot_ids()
            if len(have) >= count:
                return have
            wanted = bots.personas(count + 12)
            taken = await repo.taken_usernames([p.username for p in wanted])
            for persona in wanted:
                if len(have) >= count:
                    break
                if persona.username in taken:
                    continue
                user = await repo.add_bot(
                    username=persona.username, first_name=persona.first_name, last_name=persona.last_name,
                    school_name=persona.school_name, education_level=persona.education_level,
                    password_hash=hash_password(secrets.token_urlsafe(32)),
                )
                have.append(user.id)
            await db.commit()
            return have

    async def answer_profile(self, user_id: int) -> tuple[int, int, float | None]:
        """(answers, right ones, median seconds per answer) from the student's recent duels."""
        async with self._session() as db:
            return await DuelRepository(db).answer_profile(user_id)

    async def start(self, subject: str, a_id: int, b_id: int, starts_at: datetime,
                    ends_at: datetime) -> StartedDuel | None:
        """Picks the questions and writes the duel; None when the pool is too small."""
        async with self._session() as db:
            repo = DuelRepository(db)
            ids = await repo.pick_questions(subject, a_id, b_id, settings.DUEL_QUESTIONS, settings.DUEL_FRESH_DAYS)
            if len(ids) < settings.DUEL_QUESTIONS:
                return None
            questions = await repo.load_questions(ids)
            duel = await repo.create(subject, a_id, b_id, [q.id for q in questions], starts_at, ends_at)
            await db.commit()
            public, keys = [], {}
            for q in questions:
                options = sorted(q.options, key=lambda o: o.label)
                keys[q.id] = next(o.label for o in options if o.is_correct)
                public.append({
                    "id": q.id,
                    "text": q.question_text,
                    "table_markdown": q.table_markdown,
                    "images": [_image(i.image_url) for i in q.images],
                    "options": [{"label": o.label, "text": o.text} for o in options],
                })
            return StartedDuel(id=duel.id, questions=public, keys=keys)

    async def answer(self, duel_id: int, user_id: int, question_id: int, position: int,
                     selected: str, correct: bool, at: datetime) -> None:
        async with self._session() as db:
            await DuelRepository(db).add_answer(duel_id, user_id, question_id, position, selected, correct, at)
            await db.commit()

    async def finish(self, duel_id: int, reason: DuelEndReason, winner_id: int | None,
                     a: rules.Progress, b: rules.Progress, at: datetime) -> None:
        async with self._session() as db:
            await DuelRepository(db).finish(duel_id, reason=reason, winner_id=winner_id, a_score=a.score,
                                            b_score=b.score, a_best=a.best_streak, b_best=b.best_streak, at=at)
            await db.commit()

    async def cancel(self, duel_id: int, at: datetime) -> None:
        async with self._session() as db:
            await DuelRepository(db).cancel(duel_id, at)
            await db.commit()

    async def close_stale(self, now: datetime) -> int:
        """Scores duels a server restart left active past their clock.

        The live state died with the process; the saved answers did not.
        """
        async with self._session() as db:
            repo = DuelRepository(db)
            duels = await repo.stale(now)
            for duel in duels:
                rows = await repo.answers(duel.id)
                mine = lambda uid: [(r.position, r.is_correct, r.answered_at) for r in rows if r.user_id == uid]
                a = rules.progress_from(mine(duel.player_a_id))
                b = rules.progress_from(mine(duel.player_b_id))
                await repo.finish(duel.id, reason=DuelEndReason.interrupted,
                                  winner_id=rules.winner(duel.player_a_id, a, duel.player_b_id, b),
                                  a_score=a.score, b_score=b.score, a_best=a.best_streak, b_best=b.best_streak,
                                  at=duel.ends_at)
            await db.commit()
            return len(duels)
