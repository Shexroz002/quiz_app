"""The rules of a Bellashuv, free of I/O so they can be tested on their own."""

from dataclasses import dataclass, field
from datetime import datetime

#: What a player may send the other. Stickers only: no free text, so nothing
#: to moderate.
REACTIONS = frozenset({"clap", "fire", "wow", "oops", "fair"})


def subject_key(name: str | None) -> str:
    """The queue a subject lives in: trimmed and lower-cased.

    ``Quiz.subject`` is free text, matched the same way the catalogue filter
    matches it.
    """
    return (name or "").strip().lower()


@dataclass
class Progress:
    """One player's run through the questions."""

    answered: int = 0
    score: int = 0
    streak: int = 0
    best_streak: int = 0
    #: When the score last went up; the tie-break.
    scored_at: datetime | None = None
    last_answer_at: datetime | None = None
    results: list[bool] = field(default_factory=list)

    def record(self, correct: bool, at: datetime) -> None:
        """Adds one answer, in order."""
        self.answered += 1
        self.last_answer_at = at
        self.results.append(correct)
        if correct:
            self.score += 1
            self.streak += 1
            self.best_streak = max(self.best_streak, self.streak)
            self.scored_at = at
        else:
            self.streak = 0


def winner(a_id: int, a: Progress, b_id: int, b: Progress) -> int | None:
    """More correct answers wins; on a tie, whoever reached that score first.

    Nobody wins a 0 : 0, and an exact tie in both is a draw.
    """
    if a.score != b.score:
        return a_id if a.score > b.score else b_id
    if a.score == 0 or a.scored_at == b.scored_at:
        return None
    return a_id if a.scored_at < b.scored_at else b_id


def progress_from(rows: list[tuple[int, bool, datetime]]) -> Progress:
    """Rebuilds a player's progress from saved (position, is_correct, at) rows."""
    progress = Progress()
    for _, correct, at in sorted(rows):
        progress.record(correct, at)
    return progress


def choose_opponent(waiting: list[int], recent_pairs: dict[int, int], limit: int) -> int | None:
    """Picks who to match from the queue, longest-waiting first.

    ``recent_pairs[user]`` is how many of the player's last duels in a row were
    against that user. Somebody else is preferred once the limit is reached,
    but two players alone in a queue are still matched: a duel beats a wait.
    """
    if not waiting:
        return None
    for candidate in waiting:
        if recent_pairs.get(candidate, 0) < limit:
            return candidate
    return waiting[0]


def form(results: list[str]) -> list[str]:
    """Last five results, oldest first: 'w', 'l' or 'd'."""
    return results[-5:]
