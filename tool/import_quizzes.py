#!/usr/bin/env python3
"""Import quizzes from a Test_baza ``quiz_json.json`` file into the shared catalogue.

Every quiz is written with ``user_id = NULL`` (it belongs to nobody, so every
student of that subject sees it) and the type ``PDF``. Bellashuv takes its
questions only from catalogue quizzes that are not ``PDF``, so these stay out.

The image files are copied to ``media/quiz/system/`` beforehand; the script only
stores their paths, and refuses to start while any of them is missing.

Everything happens in one transaction. A quiz whose title is already in the
catalogue is skipped, so the script can be run again with a longer file.

Usage
-----
    python tool/import_quizzes.py /tmp/quiz_json.json --dry-run    # check, write nothing
    python tool/import_quizzes.py /tmp/quiz_json.json
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from sqlalchemy import select  # noqa: E402  (the path above has to be set first)
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine  # noqa: E402

from app.core.config import settings  # noqa: E402
from app.models import Option, Question, QuestionImage, Quiz  # noqa: E402
from app.models.quiz.quiz import QuizGenerateType  # noqa: E402
from app.services.ai.subjects import canonical_subject  # noqa: E402

#: Relative to the project root, exactly as it is stored in ``image_url``.
IMAGE_DIR = "media/quiz/system"

DIFFICULTIES = ("oson", "o'rta", "qiyin")


def difficulty(value: str) -> str:
    """Spell the level the way the clients expect it (``o‘rta`` -> ``o'rta``)."""
    return value.replace("‘", "'").replace("’", "'").strip().lower()


def find_errors(quizzes: list[dict], image_root: Path) -> list[str]:
    """Everything that would make a quiz unusable, found before the database is touched."""
    errors = []
    titles = set()
    for quiz in quizzes:
        title = quiz["quiz_title"]
        if title in titles:
            errors.append(f"{title}: sarlavha faylda takrorlangan")
        titles.add(title)
        if canonical_subject(quiz["subject"]) is None:
            errors.append(f"{title}: fan noma'lum: {quiz['subject']!r}")
        if not quiz["questions"]:
            errors.append(f"{title}: savol yo'q")

        for item in quiz["questions"]:
            where = f"{title}, {item['id']}-savol"
            if canonical_subject(item["subject"]) is None:
                errors.append(f"{where}: fan noma'lum: {item['subject']!r}")
            if difficulty(item["meta"]["difficulty"]) not in DIFFICULTIES:
                errors.append(f"{where}: qiyinlik noma'lum: {item['meta']['difficulty']!r}")
            if sum(option["is_correct"] for option in item["options"]) != 1:
                errors.append(f"{where}: to'g'ri javob bitta emas")
            for name in item["images"]:
                if Path(name).name != name:
                    errors.append(f"{where}: rasm nomi noto'g'ri: {name!r}")
                elif not (image_root / name).is_file():
                    errors.append(f"{where}: rasm topilmadi: {name}")
    return errors


def build_quiz(data: dict) -> Quiz:
    """Turn one JSON object into a catalogue quiz with its questions."""
    return Quiz(
        title=data["quiz_title"],
        subject=canonical_subject(data["subject"]),
        description=data["description"],
        user_id=None,  # the quiz belongs to nobody
        quiz_generate_type=QuizGenerateType.PDF,
        questions=[
            Question(
                question_text=item["question"],
                subject=canonical_subject(item["subject"]),
                table_markdown=item["table_markdown"] or None,
                difficulty=difficulty(item["meta"]["difficulty"]),
                topic=item["meta"]["topic"],
                images=[QuestionImage(image_url=f"{IMAGE_DIR}/{name}") for name in item["images"]],
                options=[
                    Option(label=option["id"], text=option["text"], is_correct=option["is_correct"])
                    for option in item["options"]
                ],
            )
            for item in data["questions"]
        ],
    )


async def import_quizzes(quizzes: list[dict], *, dry_run: bool) -> tuple[list[dict], int]:
    """Write the new quizzes; return them and how many were already there."""
    engine = create_async_engine(settings.DATABASE_URL)
    try:
        async with AsyncSession(engine) as db, db.begin():
            existing = set(await db.scalars(select(Quiz.title).where(Quiz.user_id.is_(None))))
            new = [quiz for quiz in quizzes if quiz["quiz_title"] not in existing]
            if not dry_run:
                db.add_all([build_quiz(quiz) for quiz in new])
        return new, len(quizzes) - len(new)
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    """Check the file, then import it."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path, help="quiz_json.json")
    parser.add_argument("--dry-run", action="store_true", help="Check everything, write nothing.")
    args = parser.parse_args(argv)

    quizzes = json.loads(args.file.read_text(encoding="utf-8"))
    errors = find_errors(quizzes, ROOT / IMAGE_DIR)
    if errors:
        print("\n".join(errors[:20]))
        print(f"\n{len(errors)} ta xato. Bazaga hech narsa yozilmadi.")
        return 1

    new, skipped = asyncio.run(import_quizzes(quizzes, dry_run=args.dry_run))
    questions = sum(len(quiz["questions"]) for quiz in new)
    images = sum(len(item["images"]) for quiz in new for item in quiz["questions"])
    print(f"{'Yoziladi' if args.dry_run else 'Yozildi'}: {len(new)} ta test, "
          f"{questions} ta savol, {images} ta rasm. Bazada bor edi: {skipped} ta test.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
