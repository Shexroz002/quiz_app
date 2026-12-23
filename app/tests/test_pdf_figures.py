"""PDF rasmlarini savolga bog'lash."""

import os
import tempfile
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import AsyncMock, patch

import fitz

from app.services.pdf.figures import (
    _clip_rect,
    _owner,
    _Span,
    _cluster,
    _dominant_separator,
    _overlaps,
    _text_line_boxes,
    _is_faint,
    _Mark,
    _rising,
    _statement,
    _tokens,
    extract_figures,
    match_figures,
    FigureBlock,
)


def _mark(number: int, y: float = 0.0, separator: str = ".") -> _Mark:
    return _Mark(number=number, x=20.0, y=y, separator=separator)


class MarkFilterTests(TestCase):
    """Savol raqami bilan savol ichidagi ro'yxat bandini ajratish."""

    def test_numbers_must_rise_inside_a_column(self):
        marks = [_mark(15), _mark(16), _mark(1), _mark(2), _mark(18)]

        self.assertEqual([m.number for m in _rising(marks)], [15, 16, 18])

    def test_the_first_mark_is_always_kept(self):
        self.assertEqual([m.number for m in _rising([_mark(7)])], [7])

    def test_the_dot_wins_when_questions_use_it(self):
        document = [
            SimpleNamespace(
                get_text=lambda _: {"blocks": [{
                    "type": 0,
                    "lines": [
                        {"bbox": (20, y, 200, y + 10),
                         "spans": [{"text": text}]}
                        for y, text in (
                            (10, "1. Birinchi savol?"),
                            (30, "2. Ikkinchi savol?"),
                            (50, "1) ro'yxat bandi"),
                        )
                    ],
                }]}
            )
        ]

        self.assertEqual(_dominant_separator(document), ".")


class WatermarkTests(TestCase):
    """Suvbelgi chizma emas."""

    def test_a_light_grey_fill_is_faint(self):
        self.assertTrue(_is_faint({"color": None, "fill": (0.753, 0.753, 0.753)}))

    def test_a_black_stroke_is_not_faint(self):
        self.assertFalse(_is_faint({"color": (0.0, 0.0, 0.0), "fill": None}))

    def test_a_drawing_without_colour_is_kept(self):
        self.assertFalse(_is_faint({"color": None, "fill": None}))


class ClusterTests(TestCase):
    """Chizma bo'laklarini butun holda birlashtirish."""

    def test_a_piece_touching_two_clusters_joins_them_all(self):
        """Eski xato: bog'lovchi chiziq faqat birinchi to'daga qo'shilardi,
        natijada chizma ikkiga bo'linib, yarmi kesib olinardi."""
        left = fitz.Rect(0, 0, 20, 20)
        right = fitz.Rect(100, 0, 120, 20)
        bridge = fitz.Rect(10, 25, 110, 45)   # ikkalasiga ham tegadi

        clusters = _cluster([left, right, bridge])

        self.assertEqual(len(clusters), 1)
        self.assertEqual(
            tuple(round(value) for value in clusters[0]), (0, 0, 120, 45)
        )

    def test_a_chain_of_pieces_becomes_one_drawing(self):
        pieces = [fitz.Rect(x, 0, x + 10, 10) for x in (0, 18, 36, 54)]

        self.assertEqual(len(_cluster(pieces)), 1)

    def test_distant_drawings_stay_apart(self):
        far = [fitz.Rect(0, 0, 20, 20), fitz.Rect(300, 400, 320, 420)]

        self.assertEqual(len(_cluster(far)), 2)

    def test_no_pieces_means_no_clusters(self):
        self.assertEqual(_cluster([]), [])


class OwnerTests(TestCase):
    """Savollardan yuqorida turgan rasm kimniki."""

    @staticmethod
    def _span(page, column, number, top, bottom):
        return _Span(page=page, column=column, number=number, top=top,
                     bottom=bottom, rect=fitz.Rect(0, top, 300, bottom))

    def test_a_figure_above_a_column_belongs_to_the_overflowing_question(self):
        """Savol matni ustun oshib ketgan: rasm o'sha savolniki."""
        spans = [
            self._span(page=1, column=0, number=8, top=700, bottom=820),
            self._span(page=1, column=1, number=9, top=300, bottom=500),
        ]

        owner = _owner(spans, page_number=1, column=1, centre_y=120)

        self.assertEqual(owner.number, 8)

    def test_a_figure_opening_a_page_belongs_to_the_question_below_it(self):
        """Bir nechta savolga umumiy shart: avval chizma, keyin savollar."""
        spans = [
            self._span(page=1, column=0, number=32, top=700, bottom=820),
            self._span(page=2, column=0, number=33, top=400, bottom=500),
        ]

        owner = _owner(spans, page_number=2, column=0, centre_y=200)

        self.assertEqual(owner.number, 33)

    def test_a_figure_inside_a_question_belongs_to_it(self):
        spans = [self._span(page=1, column=0, number=5, top=100, bottom=400)]

        owner = _owner(spans, page_number=1, column=0, centre_y=250)

        self.assertEqual(owner.number, 5)

    def test_a_column_without_questions_has_no_owner(self):
        spans = [self._span(page=1, column=0, number=5, top=100, bottom=400)]

        self.assertIsNone(_owner(spans, page_number=1, column=3, centre_y=250))


class ClipTests(TestCase):
    """Kesish chegarasi chizmaning o'ziga kirib ketmasligi kerak."""

    @staticmethod
    def _page():
        document = fitz.open()
        page = document.new_page()
        # Chizma maydoni y=100..160; uning tepasida va pastida matn satri.
        page.insert_text((20, 98), "yuqoridagi matn", fontsize=10)
        page.insert_text((20, 172), "pastdagi matn", fontsize=10)
        return document, page

    def test_a_neighbouring_line_limits_the_padding_only(self):
        document, page = self._page()
        figure = fitz.Rect(40, 100, 200, 160)

        clip = _clip_rect(page, figure, _text_line_boxes(page))

        self.assertLessEqual(clip.y0, figure.y0)
        self.assertGreaterEqual(clip.y1, figure.y1)
        document.close()

    def test_without_neighbours_the_padding_is_added(self):
        document = fitz.open()
        page = document.new_page()
        figure = fitz.Rect(40, 100, 200, 160)

        clip = _clip_rect(page, figure, [])

        self.assertLess(clip.y0, figure.y0)
        self.assertGreater(clip.y1, figure.y1)
        document.close()


class DuplicateCropTests(TestCase):
    """Bitta chizma ikki marta kesilib saqlanmasligi kerak."""

    def test_the_same_rectangle_counts_as_taken(self):
        taken = [fitz.Rect(40, 130, 160, 220)]

        self.assertTrue(_overlaps(fitz.Rect(40, 130, 160, 220), taken))

    def test_a_rectangle_inside_another_counts_as_taken(self):
        taken = [fitz.Rect(40, 130, 160, 220)]

        self.assertTrue(_overlaps(fitz.Rect(50, 140, 150, 210), taken))

    def test_a_separate_figure_is_not_taken(self):
        taken = [fitz.Rect(40, 130, 160, 220)]

        self.assertFalse(_overlaps(fitz.Rect(300, 400, 420, 500), taken))

    def test_nothing_taken_yet_means_not_taken(self):
        self.assertFalse(_overlaps(fitz.Rect(40, 130, 160, 220), []))


class TextMatchTests(TestCase):
    """Model javobini geometrik oraliqqa ulash."""

    def test_the_statement_stops_at_the_first_option(self):
        text = "19. A va B nuqtalar orasidagi sig'imni toping? A) 3C B) C"

        self.assertEqual(
            _statement(text), "A va B nuqtalar orasidagi sig'imni toping? "
        )

    def test_filler_words_are_not_tokens(self):
        self.assertEqual(_tokens("Agar bo'lsa, qiymatini toping"), set())

    def test_apostrophe_shapes_do_not_split_a_word(self):
        self.assertEqual(_tokens("ko‘rsatkich"), _tokens("ko'rsatkich"))

    def test_a_question_is_matched_to_its_own_block(self):
        blocks = [
            FigureBlock(page=1, number=11, text="11. Reostat surgichi o'ngga "
                                                "surilsa, ampermetr? A) 1",
                        paths=("reostat.png",)),
            FigureBlock(page=2, number=18, text="18. Zaryadli zarra magnit "
                                                "maydonda aylanmoqda? A) 1",
                        paths=("zarra.png",)),
        ]
        questions = [
            {"id": 1, "question": "Zaryadli zarra magnit maydonda aylanmoqda?"},
            {"id": 2, "question": "Reostat surgichi o'ngga surilsa, ampermetr?"},
        ]

        self.assertEqual(
            match_figures(blocks, questions),
            {0: ["zarra.png"], 1: ["reostat.png"]},
        )

    def test_a_shared_stem_question_still_finds_its_figure(self):
        """Model bir nechta savolga umumiy shartni har biriga qo'shib yozadi,
        PDF oraliqda esa faqat savolning o'zi turadi -- uzunliklar keskin
        farq qilsa ham moslik topilishi kerak."""
        blocks = [
            FigureBlock(page=11, number=33,
                        text="33. Hosil bo'lgan yangi jismning hajmini "
                             "(cm3) toping. A) 72",
                        paths=("shar.png",)),
        ]
        questions = [{
            "id": 33,
            "question": "Radiusi 3 cm shar yo'nilishi natijasida pastki qismi "
                        "yarim shar, yuqori qismi konus shaklidagi yangi jism "
                        "hosil qilindi. Konusning balandligi shar radiusiga "
                        "teng. Hosil bo'lgan yangi jismning hajmini toping.",
        }]

        self.assertEqual(match_figures(blocks, questions), {0: ["shar.png"]})

    def test_a_sibling_question_does_not_steal_the_figure(self):
        """Yonma-yon savollar deyarli bir xil so'zlardan iborat bo'lsa,
        taxmin qilmaymiz."""
        blocks = [
            FigureBlock(page=11, number=33,
                        text="33. Hosil bo'lgan yangi jismning hajmini toping.",
                        paths=("shar.png",)),
        ]
        questions = [
            {"id": 34, "question": "Hosil bo'lgan yangi jismning sirtini toping"},
            {"id": 35, "question": "Hosil bo'lgan yangi jismning nisbatini top"},
        ]

        self.assertEqual(match_figures(blocks, questions), {})

    def test_a_short_question_with_a_clear_winner_is_matched(self):
        """Formulalar matnga chiqmaydi, shuning uchun "vektorning uzunligini
        toping" dan ikki so'z qoladi -- lekin moslik shubhasiz bo'lsa, rasm
        baribir biriktirilishi kerak."""
        blocks = [
            FigureBlock(page=1, number=15,
                        text="15. va bo'lsa, vektorning uzunligini toping. A) 5",
                        paths=("vektor.png",)),
            FigureBlock(page=1, number=9,
                        text="9. Kubning to'la sirti bo'lsa hajmini. A) 27",
                        paths=("kub.png",)),
        ]

        matched = match_figures(
            blocks, [{"id": 1, "question": "vektorning uzunligini toping"}]
        )

        self.assertEqual(matched, {0: ["vektor.png"]})

    def test_a_short_question_matching_two_blocks_equally_is_refused(self):
        """Ikki nomzod bir xil darajada mos kelsa, taxmin qilmaymiz."""
        blocks = [
            FigureBlock(page=1, number=3,
                        text="3. vektorning uzunligini toping. A) 5",
                        paths=("bir.png",)),
            FigureBlock(page=2, number=8,
                        text="8. vektorning uzunligini toping. A) 7",
                        paths=("ikki.png",)),
        ]

        matched = match_figures(
            blocks, [{"id": 1, "question": "vektorning uzunligini toping"}]
        )

        self.assertEqual(matched, {})

    def test_a_generic_short_question_is_left_without_a_figure(self):
        blocks = [FigureBlock(page=1, number=3, text="3. Reostat surgichi "
                                                     "o'ngga surilsa? A) 1",
                              paths=("reostat.png",))]

        self.assertEqual(
            match_figures(blocks, [{"id": 1, "question": "200 litr necha dm3?"}]),
            {},
        )

    def test_two_identical_questions_leave_the_figure_unassigned(self):
        """Qaysi biriniki ekanini bilib bo'lmasa, taxmin qilmaymiz."""
        blocks = [FigureBlock(page=1, number=4, text="4. Zaryadli zarra magnit "
                                                     "maydonda aylanmoqda? A) 1",
                              paths=("zarra.png",))]
        questions = [
            {"id": 1, "question": "Zaryadli zarra magnit maydonda aylanmoqda?"},
            {"id": 2, "question": "Zaryadli zarra magnit maydonda aylanmoqda?"},
        ]

        self.assertEqual(match_figures(blocks, questions), {})

    def test_one_block_is_never_used_twice(self):
        blocks = [FigureBlock(page=1, number=4,
                              text="4. Zaryadli zarra magnit maydonda "
                                   "aylanmoqda? A) 1",
                              paths=("zarra.png",))]
        questions = [
            {"id": 1, "question": "Zaryadli zarra magnit maydonda aylanmoqda"},
            {"id": 2, "question": "Reostat surgichi o'ngga surilsa ampermetr"},
        ]

        matched = match_figures(blocks, questions)

        self.assertEqual(list(matched), [0])
        self.assertEqual(sum(len(paths) for paths in matched.values()), 1)


class ExtractionTests(TestCase):
    """To'liq yo'l: yasalgan PDF'dan rasmni kesib olish."""

    @staticmethod
    def _build(path: str) -> None:
        document = fitz.open()
        page = document.new_page()
        page.insert_text((20, 40), "1. Birinchi savol nimaga teng?", fontsize=11)
        page.insert_text((20, 60), "A) bir  B) ikki  C) uch  D) tort", fontsize=11)
        page.insert_text((20, 100), "2. Chizmadagi shakl yuzini toping?",
                         fontsize=11)
        # Quyuq chiziqli chizma: 2-savolning rasmi.
        page.draw_rect(fitz.Rect(40, 130, 160, 220), color=(0, 0, 0), width=1.5)
        page.insert_text((20, 260), "A) bes  B) olti  C) yetti  D) sakkiz",
                         fontsize=11)
        document.save(path)
        document.close()

    def test_a_drawing_is_cut_out_and_given_to_the_question_above_it(self):
        with tempfile.TemporaryDirectory() as folder:
            pdf_path = os.path.join(folder, "sinov.pdf")
            self._build(pdf_path)

            blocks = extract_figures(pdf_path, image_dir=folder)

            self.assertEqual([block.number for block in blocks], [2])
            self.assertEqual(len(blocks[0].paths), 1)
            self.assertTrue(os.path.exists(blocks[0].paths[0]))

    def test_a_pdf_without_question_numbers_yields_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            pdf_path = os.path.join(folder, "bosh.pdf")
            document = fitz.open()
            document.new_page().insert_text((20, 40), "Shunchaki matn")
            document.save(pdf_path)
            document.close()

            self.assertEqual(extract_figures(pdf_path, image_dir=folder), [])


class SaveWithFiguresTests(IsolatedAsyncioTestCase):
    """Saqlashda rasm ham, variant ham yo'qolmasligi kerak."""

    async def _save(self, figures):
        from app.models.quiz.quiz import QuizGenerateType
        from app.services.quiz import quiz_service

        added = []
        db = SimpleNamespace(
            add=added.append,
            flush=AsyncMock(),
            commit=AsyncMock(),
            refresh=AsyncMock(),
        )
        data = {
            "quiz_title": "Fizika testi",
            "subject": "Fizika",
            "description": "",
            "questions": [{
                "question": "Chizmadagi kuch?",
                "subject": "Fizika",
                "images": ["[image_1]"],
                "options": [
                    {"id": "A", "text": "bir", "is_correct": True},
                    {"id": "B", "text": "ikki", "is_correct": False},
                ],
                "meta": {},
            }],
        }
        with patch.object(quiz_service, "PDFService"):
            await quiz_service.save_quiz_from_json(
                db=db, data=data, user_id=1, pdf_path=None,
                quiz_generate_type=QuizGenerateType.PDF,
                figures=figures,
            )
        return added

    async def test_a_placed_figure_is_saved_for_its_question(self):
        added = await self._save({0: ["media/quiz/images/t/figure_1.png"]})

        images = [row for row in added if type(row).__name__ == "QuestionImage"]
        self.assertEqual([row.image_url for row in images],
                         ["media/quiz/images/t/figure_1.png"])

    async def test_options_are_still_saved_next_to_a_figure(self):
        added = await self._save({0: ["media/quiz/images/t/figure_1.png"]})

        options = [row for row in added if type(row).__name__ == "Option"]
        self.assertEqual([row.text for row in options], ["bir", "ikki"])

    async def test_without_a_figure_the_placeholder_is_still_dropped(self):
        added = await self._save(None)

        images = [row for row in added if type(row).__name__ == "QuestionImage"]
        self.assertEqual(images, [])


class FigureOutcomeTests(IsolatedAsyncioTestCase):
    """Rasm biriktirish to'liq chiqdimi -- PDF saqlanishi shunga bog'liq."""

    @staticmethod
    def _service():
        import logging

        from app.services.pdf.tasks import quiz_tasks

        service = quiz_tasks.AIQuizTaskService.__new__(quiz_tasks.AIQuizTaskService)
        service.logger = logging.getLogger("test")
        return service, quiz_tasks

    async def test_every_figure_attached_means_complete(self):
        service, quiz_tasks = self._service()
        block = type("B", (), {"paths": ("a.png",)})()

        with patch.object(quiz_tasks, "extract_figures", return_value=[block]), \
             patch.object(quiz_tasks, "match_figures", return_value={0: ["a.png"]}), \
             patch.object(quiz_tasks.os.path, "exists", return_value=True):
            outcome = await service._question_figures("/tmp/t.pdf", {"questions": []})

        self.assertTrue(outcome.complete)
        self.assertEqual(outcome.figures, {0: ["a.png"]})

    async def test_an_unattached_figure_means_incomplete(self):
        service, quiz_tasks = self._service()
        blocks = [type("B", (), {"paths": ("a.png",)})() for _ in range(3)]

        with patch.object(quiz_tasks, "extract_figures", return_value=blocks), \
             patch.object(quiz_tasks, "match_figures", return_value={0: ["a.png"]}), \
             patch.object(quiz_tasks.os.path, "exists", return_value=True):
            outcome = await service._question_figures("/tmp/t.pdf", {"questions": []})

        self.assertFalse(outcome.complete)

    async def test_a_crash_keeps_the_file_for_inspection(self):
        service, quiz_tasks = self._service()

        with patch.object(quiz_tasks, "extract_figures", side_effect=RuntimeError("x")), \
             patch.object(quiz_tasks.os.path, "exists", return_value=True):
            outcome = await service._question_figures("/tmp/t.pdf", {"questions": []})

        self.assertFalse(outcome.complete)
        self.assertIsNone(outcome.figures)

    async def test_without_a_pdf_there_is_nothing_to_keep(self):
        service, _ = self._service()

        outcome = await service._question_figures(None, {"questions": []})

        self.assertTrue(outcome.complete)


class CleanupDecisionTests(IsolatedAsyncioTestCase):
    """Chala biriktirishda PDF o'chirilmaydi."""

    @staticmethod
    async def _run(complete: bool):
        import logging

        from app.services.pdf.tasks import quiz_tasks

        service = quiz_tasks.AIQuizTaskService.__new__(quiz_tasks.AIQuizTaskService)
        service.logger = logging.getLogger("test")
        job = SimpleNamespace(id="j1", file_path="/tmp/t.pdf", user_id=1,
                              ai_provider=None)

        service._get_job_or_raise = AsyncMock(return_value=job)
        service._update_status = AsyncMock()
        service._build_progress_callback = lambda job_id: AsyncMock()
        service._build_parser = lambda name: SimpleNamespace(
            parse_pdf=AsyncMock(return_value=({"questions": []}, None))
        )
        service._question_figures = AsyncMock(
            return_value=quiz_tasks.AIQuizTaskService.FigureOutcome(None, complete)
        )
        service._save_result = AsyncMock(return_value=(7, 3))
        service._complete_job = AsyncMock()
        service._cleanup_file = AsyncMock()

        await service.process_pdf("j1")
        return service._cleanup_file

    async def test_a_complete_run_deletes_the_pdf(self):
        cleanup = await self._run(complete=True)

        cleanup.assert_awaited_once_with("/tmp/t.pdf")

    async def test_an_incomplete_run_keeps_the_pdf(self):
        cleanup = await self._run(complete=False)

        cleanup.assert_not_awaited()
