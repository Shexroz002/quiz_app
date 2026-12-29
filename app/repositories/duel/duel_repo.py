from datetime import datetime, timedelta

from sqlalchemy import Select, and_, case, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.utils.datetime import utc_now

from app.models import Option, Question, Quiz, Subject, User, UserSubject
from app.models.account.user import UserType
from app.models.duel import Duel, DuelAnswer, DuelEndReason, DuelStatus
from app.models.quiz.quiz import QuizGenerateType


def _normalized(column):
    return func.lower(func.trim(column))


def _answerable() -> Select:
    """Question ids with exactly one option marked correct.

    A question with no key, or several, cannot be scored fairly in a race.
    """
    return (
        select(Option.question_id)
        .group_by(Option.question_id)
        .having(func.count().filter(Option.is_correct.is_(True)) == 1)
    )


class DuelRepository:
    """Reads and writes for Bellashuv. Never touches session or quiz tables."""

    def __init__(self, db: AsyncSession):
        self.db = db

    # -- the question pool --------------------------------------------------
    def _pool(self) -> Select:
        """Answerable questions of the shared catalogue, with their subject.

        Only the catalogue (``quizzes.user_id IS NULL``): a student's own quiz
        is private and must not reach a stranger in a duel. Quizzes imported
        from books (type ``PDF``) are left out too (owner decision).
        """
        return (
            select(Question.id, _normalized(Quiz.subject).label("subject"))
            .join(Quiz, Quiz.id == Question.quiz_id)
            .where(
                Quiz.user_id.is_(None),
                Quiz.quiz_generate_type != QuizGenerateType.PDF,
                Quiz.subject.is_not(None),
                Question.id.in_(_answerable()),
            )
        )

    async def pool_sizes(self) -> dict[str, int]:
        """How many duel questions each subject has, by subject key."""
        pool = self._pool().subquery()
        result = await self.db.execute(select(pool.c.subject, func.count()).group_by(pool.c.subject))
        return {subject: count for subject, count in result.all() if subject}

    async def pick_questions(self, subject: str, a_id: int, b_id: int, count: int, fresh_days: int) -> list[int]:
        """``count`` random questions, those neither player met in a recent duel first."""
        pool = self._pool().subquery()
        since = utc_now() - timedelta(days=fresh_days)
        seen = (
            select(DuelAnswer.question_id)
            .where(DuelAnswer.user_id.in_([a_id, b_id]), DuelAnswer.answered_at >= since)
        )
        stale = case((pool.c.id.in_(seen), 1), else_=0)
        result = await self.db.execute(
            select(pool.c.id).where(pool.c.subject == subject).order_by(stale, func.random()).limit(count)
        )
        return list(result.scalars().all())

    async def load_questions(self, ids: list[int]) -> list[Question]:
        """The questions with their options and images, in the given order."""
        result = await self.db.execute(
            select(Question)
            .where(Question.id.in_(ids))
            .options(selectinload(Question.options), selectinload(Question.images))
        )
        by_id = {q.id: q for q in result.scalars().all()}
        return [by_id[i] for i in ids if i in by_id]

    async def subject_names(self, user_id: int) -> dict[str, str]:
        """Display names of subjects, by key: the student's picks, or all when none."""
        picked = await self.db.execute(
            select(Subject.name).join(UserSubject, UserSubject.subject_id == Subject.id).where(UserSubject.user_id == user_id)
        )
        names = list(picked.scalars().all())
        if not names:
            names = list((await self.db.execute(select(Subject.name))).scalars().all())
        return {name.strip().lower(): name.strip() for name in names if name and name.strip()}

    # -- writing ------------------------------------------------------------
    async def create(self, subject: str, a_id: int, b_id: int, question_ids: list[int],
                     starts_at: datetime, ends_at: datetime) -> Duel:
        duel = Duel(subject=subject, status=DuelStatus.active, player_a_id=a_id, player_b_id=b_id,
                    question_ids=question_ids, starts_at=starts_at, ends_at=ends_at)
        self.db.add(duel)
        await self.db.flush()
        return duel

    async def add_answer(self, duel_id: int, user_id: int, question_id: int, position: int,
                         selected: str, correct: bool, at: datetime) -> None:
        self.db.add(DuelAnswer(duel_id=duel_id, user_id=user_id, question_id=question_id, position=position,
                               selected_option=selected, is_correct=correct, answered_at=at))
        await self.db.flush()

    async def finish(self, duel_id: int, *, reason: DuelEndReason, winner_id: int | None, a_score: int,
                     b_score: int, a_best: int, b_best: int, at: datetime) -> None:
        await self.db.execute(
            update(Duel)
            .where(Duel.id == duel_id, Duel.status == DuelStatus.active)
            .values(status=DuelStatus.finished, end_reason=reason, winner_id=winner_id, a_score=a_score,
                    b_score=b_score, a_best_streak=a_best, b_best_streak=b_best, finished_at=at)
        )

    async def cancel(self, duel_id: int, at: datetime) -> None:
        await self.db.execute(
            update(Duel).where(Duel.id == duel_id, Duel.status == DuelStatus.active)
            .values(status=DuelStatus.cancelled, finished_at=at)
        )

    # -- reading ------------------------------------------------------------
    async def get(self, duel_id: int) -> Duel | None:
        return await self.db.get(Duel, duel_id)

    async def answers(self, duel_id: int) -> list[DuelAnswer]:
        result = await self.db.execute(
            select(DuelAnswer).where(DuelAnswer.duel_id == duel_id).order_by(DuelAnswer.user_id, DuelAnswer.position)
        )
        return list(result.scalars().all())

    async def stale(self, now: datetime) -> list[Duel]:
        """Duels still marked active although their clock has run out."""
        result = await self.db.execute(select(Duel).where(Duel.status == DuelStatus.active, Duel.ends_at < now))
        return list(result.scalars().all())

    async def users(self, ids: list[int]) -> dict[int, User]:
        result = await self.db.execute(select(User).where(User.id.in_(ids)))
        return {u.id: u for u in result.scalars().all()}

    def _finished_for(self, user_id: int) -> Select:
        return select(Duel).where(
            Duel.status == DuelStatus.finished,
            or_(Duel.player_a_id == user_id, Duel.player_b_id == user_id),
        )

    async def history(self, user_id: int, limit: int, subject: str | None = None) -> list[Duel]:
        stmt = self._finished_for(user_id)
        if subject is not None:
            stmt = stmt.where(Duel.subject == subject)
        result = await self.db.execute(stmt.order_by(Duel.finished_at.desc(), Duel.id.desc()).limit(limit))
        return list(result.scalars().all())

    async def recent_opponents(self, user_id: int, limit: int) -> list[int]:
        """Opponents of the player's latest duels, newest first."""
        duels = await self.history(user_id, limit)
        return [d.player_b_id if d.player_a_id == user_id else d.player_a_id for d in duels]

    async def head_to_head(self, a_id: int, b_id: int) -> tuple[int, int]:
        """(a's wins, b's wins) over every finished duel between the two."""
        pair = or_(
            and_(Duel.player_a_id == a_id, Duel.player_b_id == b_id),
            and_(Duel.player_a_id == b_id, Duel.player_b_id == a_id),
        )
        result = await self.db.execute(
            select(
                func.count().filter(Duel.winner_id == a_id),
                func.count().filter(Duel.winner_id == b_id),
            ).where(Duel.status == DuelStatus.finished, pair)
        )
        a_wins, b_wins = result.one()
        return a_wins, b_wins

    async def best_streak(self, user_id: int, exclude_duel_id: int | None = None) -> int:
        """The player's longest run of correct answers in any finished duel."""
        mine = case((Duel.player_a_id == user_id, Duel.a_best_streak), else_=Duel.b_best_streak)
        stmt = select(func.coalesce(func.max(mine), 0)).where(
            Duel.status == DuelStatus.finished,
            or_(Duel.player_a_id == user_id, Duel.player_b_id == user_id),
        )
        if exclude_duel_id is not None:
            stmt = stmt.where(Duel.id != exclude_duel_id)
        return int((await self.db.execute(stmt)).scalar_one())

    async def totals(self, user_id: int) -> tuple[int, int]:
        """(finished duels, wins) for a player across subjects."""
        result = await self.db.execute(
            select(func.count(), func.count().filter(Duel.winner_id == user_id)).where(
                Duel.status == DuelStatus.finished,
                or_(Duel.player_a_id == user_id, Duel.player_b_id == user_id),
            )
        )
        games, wins = result.one()
        return games, wins

    async def subject_records(self, user_id: int) -> dict[str, list[str]]:
        """Every finished duel's result per subject, oldest first: 'w', 'l' or 'd'."""
        result = await self.db.execute(
            select(Duel.subject, Duel.winner_id)
            .where(Duel.status == DuelStatus.finished,
                   or_(Duel.player_a_id == user_id, Duel.player_b_id == user_id))
            .order_by(Duel.finished_at, Duel.id)
        )
        records: dict[str, list[str]] = {}
        for subject, winner_id in result.all():
            mark = "d" if winner_id is None else ("w" if winner_id == user_id else "l")
            records.setdefault(subject, []).append(mark)
        return records

    # -- the stand-in players ----------------------------------------------
    async def bot_ids(self) -> list[int]:
        """Every bot account, oldest first."""
        result = await self.db.execute(select(User.id).where(User.is_bot.is_(True)).order_by(User.id))
        return list(result.scalars().all())

    async def taken_usernames(self, names: list[str]) -> set[str]:
        result = await self.db.execute(select(User.username).where(User.username.in_(names)))
        return set(result.scalars().all())

    async def add_bot(self, *, username: str, first_name: str, last_name: str, school_name: str,
                      education_level, password_hash: str) -> User:
        user = User(username=username, first_name=first_name, last_name=last_name, school_name=school_name,
                    education_level=education_level, password_hash=password_hash, is_bot=True,
                    is_active=True, role=UserType.schoolboy)
        self.db.add(user)
        await self.db.flush()
        return user

    async def answer_profile(self, user_id: int, limit: int = 200) -> tuple[int, int, float | None]:
        """(answers, right ones, median seconds between answers) over the latest ``limit``.

        Gaps over two minutes are left out: that is a phone put down, not thinking.
        """
        latest = (
            select(DuelAnswer.duel_id, DuelAnswer.position, DuelAnswer.is_correct, DuelAnswer.answered_at)
            .where(DuelAnswer.user_id == user_id)
            .order_by(DuelAnswer.answered_at.desc())
            .limit(limit)
            .subquery()
        )
        gap = func.extract(
            "epoch",
            latest.c.answered_at
            - func.lag(latest.c.answered_at).over(partition_by=latest.c.duel_id, order_by=latest.c.position),
        ).label("gap")
        rows = (await self.db.execute(select(latest.c.is_correct, gap))).all()
        right = sum(1 for correct, _ in rows if correct)
        gaps = sorted(float(g) for _, g in rows if g is not None and 0 < float(g) <= 120)
        median = gaps[len(gaps) // 2] if gaps else None
        return len(rows), right, median
