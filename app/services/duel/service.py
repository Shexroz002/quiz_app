from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database.base import get_db
from app.models import User
from app.models.duel import Duel, DuelStatus
from app.repositories.duel.duel_repo import DuelRepository
from app.schemas.duel.duel import (
    DuelDetail,
    DuelHistoryItem,
    DuelOverview,
    DuelPlayer,
    DuelReviewOption,
    DuelReviewQuestion,
    DuelSubject,
)
from app.services.duel import rules
from app.services.duel.live import duel_hub
from app.services.duel.store import _image


def _player(user: User | None, user_id: int) -> DuelPlayer:
    if user is None:
        return DuelPlayer(user_id=user_id)
    return DuelPlayer(
        user_id=user.id,
        first_name=user.first_name,
        last_name=user.last_name,
        username=user.username,
        profile_image=_image(user.profile_image) if user.profile_image else None,
        school_name=user.school_name,
        education_level=user.education_level.value if user.education_level else None,
    )


def _sides(duel: Duel, user_id: int) -> tuple[int, int, int, int, int]:
    """(opponent id, my score, their score, my best streak, their best streak)."""
    if duel.player_a_id == user_id:
        return duel.player_b_id, duel.a_score, duel.b_score, duel.a_best_streak, duel.b_best_streak
    return duel.player_a_id, duel.b_score, duel.a_score, duel.b_best_streak, duel.a_best_streak


def _result(duel: Duel, user_id: int) -> str | None:
    if duel.status != DuelStatus.finished:
        return None
    if duel.winner_id is None:
        return "draw"
    return "win" if duel.winner_id == user_id else "loss"


class DuelService:
    """What the app reads about Bellashuv over HTTP. Writes happen on the socket."""

    def __init__(self, db: AsyncSession):
        self.repo = DuelRepository(db)

    async def overview(self, user: User) -> DuelOverview:
        games, wins = await self.repo.totals(user.id)
        return DuelOverview(waiting=duel_hub.waiting(), games=games, wins=wins)

    async def subjects(self, user: User) -> list[DuelSubject]:
        names = await self.repo.subject_names(user.id)
        pool = await self.repo.pool_sizes()
        records = await self.repo.subject_records(user.id)
        keys = sorted(set(names) | {k for k in records if k in pool}, key=lambda k: names.get(k, k))
        items = []
        for key in keys:
            marks = records.get(key, [])
            items.append(DuelSubject(
                subject=key,
                name=names.get(key, key.capitalize()),
                playable=pool.get(key, 0) >= settings.DUEL_QUESTIONS,
                games=len(marks),
                wins=marks.count("w"),
                form=rules.form(marks),
                waiting=duel_hub.waiting(key),
            ))
        # Subjects that can be played first; within each group, the order above.
        return sorted(items, key=lambda s: not s.playable)

    async def history(self, user: User, limit: int) -> list[DuelHistoryItem]:
        duels = await self.repo.history(user.id, limit)
        opponents = await self.repo.users([_sides(d, user.id)[0] for d in duels])
        items = []
        for duel in duels:
            opponent_id, mine, theirs, _, _ = _sides(duel, user.id)
            items.append(DuelHistoryItem(
                duel_id=duel.id, subject=duel.subject, finished_at=duel.finished_at,
                opponent=_player(opponents.get(opponent_id), opponent_id),
                my_score=mine, opponent_score=theirs, result=_result(duel, user.id),
            ))
        return items

    async def detail(self, user: User, duel_id: int) -> DuelDetail:
        duel = await self.repo.get(duel_id)
        if duel is None or user.id not in (duel.player_a_id, duel.player_b_id):
            raise HTTPException(status_code=404, detail="Bellashuv topilmadi")
        if duel.status == DuelStatus.active:
            # The questions and keys must not leave the server mid-duel.
            raise HTTPException(status_code=409, detail="Bellashuv hali tugamagan")
        opponent_id, mine, theirs, my_best, _ = _sides(duel, user.id)
        users = await self.repo.users([user.id, opponent_id])
        a_wins, b_wins = await self.repo.head_to_head(user.id, opponent_id)
        answers = {a.position: a for a in await self.repo.answers(duel.id) if a.user_id == user.id}
        questions = await self.repo.load_questions(list(duel.question_ids))
        review = []
        for position, q in enumerate(questions, start=1):
            options = sorted(q.options, key=lambda o: o.label)
            key = next((o.label for o in options if o.is_correct), "")
            answer = answers.get(position)
            review.append(DuelReviewQuestion(
                position=position, question_id=q.id, text=q.question_text, table_markdown=q.table_markdown,
                images=[_image(i.image_url) for i in q.images],
                options=[DuelReviewOption(label=o.label, text=o.text) for o in options],
                correct_option=key, selected=answer.selected_option if answer else None,
                is_correct=bool(answer and answer.is_correct),
            ))
        return DuelDetail(
            duel_id=duel.id, subject=duel.subject, status=duel.status.value,
            end_reason=duel.end_reason.value if duel.end_reason else None, finished_at=duel.finished_at,
            me=_player(users.get(user.id), user.id), opponent=_player(users.get(opponent_id), opponent_id),
            my_score=mine, opponent_score=theirs, my_best_streak=my_best, result=_result(duel, user.id),
            head_to_head={"me": a_wins, "opponent": b_wins}, questions=review,
        )


def get_duel_service(db: AsyncSession = Depends(get_db)) -> DuelService:
    return DuelService(db)
