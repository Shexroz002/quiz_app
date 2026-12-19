from datetime import datetime

from pydantic import BaseModel


class DuelOverview(BaseModel):
    """The home card: who is waiting now, and the student's own record."""

    waiting: int
    games: int
    wins: int


class DuelSubject(BaseModel):
    """One subject the student may duel in."""

    subject: str
    name: str
    #: Enough answerable questions for a full duel.
    playable: bool
    games: int
    wins: int
    #: Last five results, oldest first: 'w', 'l' or 'd'.
    form: list[str]
    waiting: int


class DuelPlayer(BaseModel):
    user_id: int
    first_name: str | None = None
    last_name: str | None = None
    username: str | None = None
    profile_image: str | None = None
    school_name: str | None = None
    education_level: str | None = None


class DuelHistoryItem(BaseModel):
    duel_id: int
    subject: str
    finished_at: datetime | None
    opponent: DuelPlayer
    my_score: int
    opponent_score: int
    #: 'win', 'loss' or 'draw'.
    result: str


class DuelReviewOption(BaseModel):
    label: str
    text: str


class DuelReviewQuestion(BaseModel):
    position: int
    question_id: int
    text: str
    table_markdown: str | None = None
    images: list[str]
    options: list[DuelReviewOption]
    correct_option: str
    #: None when the student did not get to it.
    selected: str | None = None
    is_correct: bool


class DuelDetail(BaseModel):
    duel_id: int
    subject: str
    status: str
    end_reason: str | None
    finished_at: datetime | None
    me: DuelPlayer
    opponent: DuelPlayer
    my_score: int
    opponent_score: int
    my_best_streak: int
    result: str | None
    head_to_head: dict[str, int]
    questions: list[DuelReviewQuestion]
