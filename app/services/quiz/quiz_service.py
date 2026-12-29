import logging
import re
from typing import Optional

from fastapi import Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.teacher.quiz.params.quiz_filter import TeacherQuizListFilterSchema
from app.core.database.base import get_db
from app.models.quiz import Quiz, Question, Option, QuestionImage
from app.models.quiz.quiz import Quiz, QuizGenerateType
from app.services.ai.subjects import canonical_subject, resolve_quiz_subject
from app.repositories.quiz.quiz_repo import QuizRepository
from app.services.ai.ai_report_generation import report_generation
from app.services.ai.base import ProgressCb
from app.services.pdf.pdf_service import PDFService
from app.services.quiz.catalog import build_sections


class QuizService:

    def __init__(self, db: AsyncSession):
        self.repo = QuizRepository(db)

    async def list(self, user_id: int):
        return await self.repo.list(user_id)

    async def catalog_subjects(self, user_id: int):
        """Test bazasidagi fanlar ro'yxati."""
        return await self.repo.catalog_subjects(user_id)

    async def catalog_subject_tree(self, user_id: int, subject: str):
        """Bitta fanning to'plam → bob → test daraxti.

        Fan bo'sh bo'lsa 404: manzil noto'g'ri yozilgan yoki o'quvchi bu fanni
        ro'yxatdan o'tishda tanlamagan. Ikkala holda ham bo'sh daraxt o'rniga
        aniq xato foydaliroq.
        """
        rows = await self.repo.catalog_tests(user_id, subject)
        if not rows:
            raise HTTPException(404, "Bunday fan test bazasida topilmadi.")
        sections = build_sections(
            (row["id"], row["title"] or "", row["question_count"]) for row in rows
        )
        return {
            # Saqlangan yozilishi qaytadi, manzilda kelgani emas.
            "subject": next(
                (row["subject"] for row in rows if row.get("subject")), subject
            ),
            "test_count": sum(section.test_count for section in sections),
            "sections": sections,
        }

    async def get(self, quiz_id: int, user_id: int):
        return await self.repo.get(quiz_id, user_id)

    async def update(self, quiz_id: int, user_id: int, update_data: dict):
        quiz = await self.repo.update(quiz_id, user_id, update_data)
        if quiz is None:
            # The list also carries the shared catalogue, which nobody may edit.
            raise HTTPException(404, "Quiz not found")
        return quiz

    async def delete(self, quiz_id: int, user_id: int):
        quiz = await self.repo.delete(quiz_id, user_id)
        if quiz is None:
            raise HTTPException(404, "Quiz not found")
        return quiz

    async def quiz_answer_list(self, quiz_id: int):
        def conver_list_do_dict(lst):
            return {item['id']: item['label'] for item in lst}

        return conver_list_do_dict(await self.repo.quiz_answer_by_id(quiz_id))

    async def quiz_list(self, user_id, **kwargs):
        return await self.repo.quiz_list(user_id, **kwargs)

    async def get_teacher_quizzes(self, user_id,  filters: TeacherQuizListFilterSchema):
        return await self.repo.get_teacher_quizzes(user_id, filters)

    async def get_quiz_statistics(self, quiz_id: int, user_id: int):
        quiz = self.repo.get(quiz_id, user_id)
        if not quiz:
            raise ValueError("Quiz not found or access denied")
        return await self.repo.get_quiz_statistics(quiz_id)

    async def detail(self, user_id, quiz_id):
        quiz = await self.repo.detail(user_id, quiz_id)
        if quiz is None:
            raise HTTPException(404, "Quiz not found")
        # Transient, never persisted: the client needs the same answer the list
        # gives, so a catalogue quiz does not offer an edit that would 404.
        quiz.is_update = quiz.user_id is not None and quiz.user_id == user_id
        return quiz

    async def topic_statistics(self, user_id: int, subject: str, search: str | None = None):
        return await self.repo.get_topic_statistics(user_id, subject, search)

    async def subject_statistics(self, user_id: int):
        return await self.repo.get_subject_statistics(user_id)

    async def recommendation(self, user_id: int):
        subject_statistics = await self.repo.get_subject_statistics(user_id)
        recommendation_text = report_generation(subject_statistics)
        return recommendation_text

    async def overall_statistic_cards(self, user_id: int):
        return await self.repo.get_overall_statistic_cards(user_id)


def get_quiz_service(db: AsyncSession = Depends(get_db)) -> QuizService:
    return QuizService(db)


async def save_quiz_from_json(
        db: AsyncSession,
        data: dict,
        pdf_path: str,
        user_id: int,
        quiz_generate_type: QuizGenerateType,
        progress: Optional[ProgressCb] = None,
        image_map: Optional[dict[str, str]] = None,
        fallback_subject: Optional[str] = None,
        figures: Optional[dict[int, list[str]]] = None,
) -> tuple[int, int]:
    # Resolved before anything is written: an unfilable quiz must not be stored
    # half-way, and the error should reach the user unchanged.
    subject = resolve_quiz_subject(data, fallback_subject)

    try:
        quiz = Quiz(
            title=data["quiz_title"],
            subject=subject,
            description=data.get("description"),
            user_id=user_id,
            quiz_generate_type=quiz_generate_type
        )
        db.add(quiz)
        await db.flush()

        pdf_server = PDFService()
        pdf_images={}
        if pdf_path and image_map:
            pdf_images = pdf_server.save_image_map(pdf_path,image_map)

        question_count = 0
        pdf_images_list = list(pdf_images.values())
        image_count = 0
        for position, q in enumerate(data["questions"]):
            question = Question(
                quiz_id=quiz.id,
                question_text=q["question"],
                subject=canonical_subject(q.get("subject")) or subject,
                table_markdown=q.get("table_markdown"),
                difficulty=q.get("meta", {}).get("difficulty"),
                topic=q.get("meta", {}).get("topic"),
            )
            db.add(question)
            await db.flush()

            # PDF'dagi joylashuv bo'yicha topilgan rasm modelning "images"
            # ro'yxatidan ishonchliroq: model "A va B nuqtalar orasidagi
            # sig'im" kabi savolda rasmni umuman tilga olmaydi.
            placed = (figures or {}).get(position)
            if placed:
                for path in placed:
                    db.add(QuestionImage(question_id=question.id, image_url=path))
            else:
                for img_url in q.get("images", []):
                    mapped = image_count < len(pdf_images_list)
                    image_url = pdf_images_list[image_count] if mapped else img_url
                    image_count += 1

                    # Ortida fayl yo'q joy egallovchi ("[image_1]") rasm
                    # manzili emas: uni saqlasak, testda buzuq rasm
                    # ko'rinadi. Rasm qaytarmaydigan provayderlarda shunday.
                    if not mapped and not str(img_url).startswith(("http://", "https://")):
                        continue

                    db.add(
                        QuestionImage(
                            question_id=question.id,
                            image_url=image_url
                        )
                    )

            for opt in q.get("options", []):
                db.add(
                    Option(
                        question_id=question.id,
                        label=opt["id"].upper() if opt.get("id") else '',
                        text=opt["text"],
                        is_correct=opt["is_correct"],
                    )
                )

            question_count += 1

        await db.commit()
        return quiz.id, question_count

    except Exception as e:
        await db.rollback()
        if progress:
            await progress(100, "",
                           "Testni saqlashda xatolik yuz berdi. Iltimos, ma'lumotlarni tekshiring va qayta urinib ko‘ring.")
        logging.exception("Failed to save quiz from JSON: %s", e)
        raise
