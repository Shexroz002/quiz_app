import copy
import tempfile
from pathlib import Path
from unittest import TestCase

from app.models.quiz.quiz import QuizGenerateType
from app.repositories.duel.duel_repo import DuelRepository
from tool.import_quizzes import build_quiz, find_errors

QUIZ = {
    "quiz_title": "Aylana",
    "subject": "Matematika",
    "description": "Aylana bo'yicha test",
    "questions": [{
        "id": 1,
        "question": "Radius?",
        "images": ["a.png"],
        "subject": "Matematika",
        "table_markdown": "",
        "options": [
            {"id": "A", "text": "1", "is_correct": False},
            {"id": "B", "text": "2", "is_correct": True},
        ],
        "meta": {"difficulty": "o‘rta", "topic": "Geometriya"},
    }],
}


class ImportQuizzesTests(TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.images = Path(folder.name)
        (self.images / "a.png").touch()
        self.quiz = copy.deepcopy(QUIZ)

    def test_the_quiz_belongs_to_nobody_and_is_marked_pdf(self):
        quiz = build_quiz(self.quiz)
        self.assertIsNone(quiz.user_id)
        self.assertEqual(quiz.quiz_generate_type, QuizGenerateType.PDF)
        question = quiz.questions[0]
        self.assertEqual(question.difficulty, "o'rta")
        self.assertIsNone(question.table_markdown)
        self.assertEqual(question.images[0].image_url, "media/quiz/system/a.png")
        self.assertEqual([o.label for o in question.options if o.is_correct], ["B"])

    def test_a_good_file_has_no_errors(self):
        self.assertEqual(find_errors([self.quiz], self.images), [])

    def test_a_missing_image_and_a_missing_key_are_reported(self):
        self.quiz["questions"][0]["images"] = ["b.png"]
        self.quiz["questions"][0]["options"][1]["is_correct"] = False
        self.assertEqual(len(find_errors([self.quiz], self.images)), 2)

    def test_a_repeated_title_is_reported(self):
        self.assertEqual(len(find_errors([self.quiz, self.quiz], self.images)), 1)

    def test_imported_quizzes_stay_out_of_the_duel_pool(self):
        self.assertIn("quizzes.quiz_generate_type !=", str(DuelRepository(None)._pool()))
