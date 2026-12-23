"""The stand-in players of Bellashuv.

When a student waits alone in a queue for ``DUEL_BOT_AFTER_SEC``, the hub
matches them with one of these accounts and plays its side here: it answers in
order, at a pupil's pace, about as well as the student does, and now and then
sends a sticker. Nothing marks the opponent as a bot on the student's side.

Free of I/O so the behaviour can be tested on its own; the hub supplies the
clock, the questions and the keys.
"""

import math
import random
from dataclasses import dataclass

from app.models.account.user import EducationLevel

MALE = ["Abdulloh", "Akmal", "Alisher", "Asadbek", "Bekzod", "Bobur", "Doniyor", "Elyor", "Farrux",
        "Hasan", "Islom", "Jasur", "Javohir", "Muhammadali", "Nodir", "Otabek", "Sardor", "Shohruh",
        "Sherzod", "Ulug‘bek", "Umid", "Xurshid", "Yusuf", "Zafar"]
FEMALE = ["Dilnoza", "Gulnoza", "Kamola", "Madina", "Malika", "Mohinur", "Nigora", "Nilufar",
          "Ozoda", "Sabina", "Sevara", "Shahnoza", "Shahzoda", "Zarina", "Zilola", "Mubina"]
#: Surnames in their male form; a girl's takes "-a" (Karimov → Karimova).
SURNAMES = ["Abdullayev", "Alimov", "Aminov", "Ergashev", "Hakimov", "Ismoilov", "Jo‘rayev",
            "Karimov", "Mahmudov", "Mirzayev", "Nazarov", "Normatov", "Qodirov", "Rahimov",
            "Rasulov", "Saidov", "Sobirov", "Tursunov", "Umarov", "Usmonov", "Valiyev", "Yusupov",
            "Xolmatov", "Zokirov"]
GRADES = [EducationLevel.CLASS_7, EducationLevel.CLASS_8, EducationLevel.CLASS_9,
          EducationLevel.CLASS_10, EducationLevel.CLASS_11]

#: What a student who has not played yet is assumed to manage.
DEFAULT_ACCURACY = 0.6
#: Seconds between answers for a student with no history.
DEFAULT_PACE = 18.0
#: Below this many answers a student's own numbers are not trusted.
MIN_HISTORY = 10


@dataclass(frozen=True)
class Persona:
    """A bot account's public face."""

    username: str
    first_name: str
    last_name: str
    school_name: str
    education_level: EducationLevel


def personas(count: int, seed: int = 2026) -> list[Persona]:
    """``count`` distinct, plausible pupils, the same list on every run.

    Seeded, so the roster can be topped up later without renaming anyone.
    """
    rng = random.Random(seed)
    out: list[Persona] = []
    used: set[str] = set()
    while len(out) < count:
        girl = rng.random() < 0.45
        first = rng.choice(FEMALE if girl else MALE)
        last = rng.choice(SURNAMES) + ("a" if girl else "")
        if (first, last) in {(p.first_name, p.last_name) for p in out}:
            continue
        handle = _latin(first).lower()
        style = rng.randrange(3)
        username = (f"{handle}_{_latin(last).lower()[:6]}" if style == 0
                    else f"{handle}{rng.randrange(7, 99)}" if style == 1
                    else f"{handle}.{_latin(last).lower()[0]}{rng.randrange(1, 9)}")
        if username in used:
            continue
        used.add(username)
        out.append(Persona(
            username=username,
            first_name=first,
            last_name=last,
            school_name=f"{rng.randrange(1, 320)}-maktab",
            education_level=rng.choice(GRADES),
        ))
    return out


def _latin(text: str) -> str:
    """A username-safe spelling: "Ulug‘bek" → "Ulugbek"."""
    return "".join(ch for ch in text if ch.isascii() and ch.isalnum())


@dataclass
class Style:
    """How one bot plays one duel."""

    #: Chance of a right answer before the run adjusts it.
    accuracy: float
    #: Mean seconds per answer.
    pace: float


def style_for(student_accuracy: float | None, student_pace: float | None, answered: int,
              rng: random.Random) -> Style:
    """A bot about as good and as quick as the student, never a copy.

    A student with little history meets an average pupil.
    """
    trusted = answered >= MIN_HISTORY
    accuracy = student_accuracy if trusted and student_accuracy is not None else DEFAULT_ACCURACY
    pace = student_pace if trusted and student_pace else DEFAULT_PACE
    return Style(
        accuracy=min(0.9, max(0.3, accuracy + rng.uniform(-0.12, 0.08))),
        pace=min(35.0, max(8.0, pace * rng.uniform(0.85, 1.2))),
    )


def answer_delay(question: dict, style: Style, rng: random.Random) -> float:
    """Seconds the bot "reads and thinks" before answering one question.

    Longer text, a table or a picture take longer; the spread is log-normal,
    like people's, so most answers come near the pace and a few much later.
    """
    words = len((question.get("text") or "").split())
    words += sum(len((o.get("text") or "").split()) for o in question.get("options", []))
    weight = 0.75 + min(words, 80) / 80 * 0.6
    if question.get("table_markdown") or question.get("images"):
        weight += 0.3
    seconds = style.pace * weight * math.exp(rng.gauss(0, 0.35) - 0.06)
    return min(60.0, max(3.5, seconds))


#: Once the student has finished, the bot's delays shrink to this share.
HURRY = 0.45


def hurry(delay: float, student_done: bool) -> float:
    """A bot left alone on the board speeds up, so the student is not kept waiting.

    Still uneven, like someone rushing: the delay is scaled, not replaced.
    """
    return max(2.5, delay * HURRY) if student_done else delay


def fit_to_clock(delay: float, left_seconds: float, questions_left: int) -> float:
    """Shortens a delay so the bot still reaches the last question in time."""
    if questions_left <= 0:
        return delay
    budget = max(1.0, left_seconds * 0.9) / questions_left
    return min(delay, max(1.5, budget))


def chance_right(style: Style, last_right: bool | None, lead: int) -> float:
    """This answer's chance: a little streaky, and easing off when far ahead.

    ``lead`` is the bot's score minus the student's.
    """
    p = style.accuracy
    if last_right is True:
        p += 0.05
    elif last_right is False:
        p -= 0.05
    if lead >= 4:
        p -= 0.1
    elif lead <= -4:
        p += 0.05
    return min(0.95, max(0.15, p))


def pick_option(labels: list[str], key: str, right: bool, rng: random.Random) -> str:
    """The key, or one of the other options."""
    if right:
        return key
    wrong = [label for label in labels if label != key]
    return rng.choice(wrong) if wrong else key


def reaction(streak: int, right: bool, done: bool, rng: random.Random) -> str | None:
    """A sticker now and then, the way pupils send them: mostly on a run."""
    if done:
        return rng.choice(["fair", "clap"]) if rng.random() < 0.25 else None
    if right and streak in (3, 5, 8) and rng.random() < 0.35:
        return "fire"
    if not right and rng.random() < 0.08:
        return "oops"
    return None
