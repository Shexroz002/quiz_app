"""Test bazasi daraxti -- sarlavhadan o'qiladigan fan → to'plam → bob.

Bu yerdagi sinovlar ikki narsani qo'riqlaydi. Birinchisi: hech bir test
yo'qolmasligi. Qolip o'zgarsa ham, tushunarsiz sarlavha "Aralash" bo'limida
baribir ko'rinishi kerak -- aks holda o'quvchi testni topa olmaydi va buning
sababi hech qayerda ko'rinmaydi.

Ikkinchisi: qatorlar takrorlanmasligi. Bob nomi tepada turganda test nomi
ham o'shani qaytarsa, ro'yxat o'qilmaydigan bo'lib qoladi.

Sarlavhalar haqiqiy bazadan olingan.
"""

from unittest import TestCase

from app.services.quiz.catalog import (
    GRADE_SECTION,
    MIXED_SECTION,
    VARIANT_SECTION,
    build_sections,
    parse_title,
    slugify,
)


class ParseTitleTests(TestCase):
    def test_a_chapter_title_gives_collection_chapter_and_test_number(self):
        parsed = parse_title("Geometriya, 29-bob: Aralash bo‘lim (3-test)")
        self.assertEqual(parsed.section, "Geometriya")
        self.assertEqual(parsed.chapter, "Aralash bo'lim")
        self.assertEqual(parsed.chapter_no, 29)
        self.assertEqual(parsed.test_no, 3)
        self.assertEqual(parsed.label, "3-test")

    def test_the_three_chapter_words_are_the_same_level(self):
        for title, word in (
            ("Geometriya, 7-bob: Uchburchak", "bob"),
            ("Turkcha fizika masalalari, 55-bo‘lim: To‘lqin", "bo‘lim"),
            ("AYT fizika 2025, 13-modul: Dinamika", "modul"),
        ):
            with self.subTest(word=word):
                parsed = parse_title(title)
                self.assertIsNotNone(parsed.chapter)
                self.assertNotEqual(parsed.section, MIXED_SECTION)

    def test_a_chapter_without_a_test_number_is_named_after_its_chapter(self):
        # Yagona test bo'lgan bobda "1-test" deyish hech nima qo'shmaydi.
        parsed = parse_title("AYT fizika 2025, 1-modul: Vektorlar")
        self.assertIsNone(parsed.test_no)
        self.assertEqual(parsed.label, "Vektorlar")

    def test_a_grade_title_groups_by_class_and_keeps_its_own_name(self):
        parsed = parse_title("7-sinf, Jahon tarixi (tushish ehtimoli yuqori savollar)")
        self.assertEqual(parsed.section, GRADE_SECTION)
        self.assertEqual(parsed.chapter, "7-sinf")
        self.assertEqual(parsed.label, "Jahon tarixi (tushish ehtimoli yuqori savollar)")

    def test_a_variant_title_goes_to_its_own_section(self):
        for title in ("Tarix, 11-variant (DTM 2023)", "Tarix, 8002551-variant"):
            with self.subTest(title=title):
                self.assertEqual(parse_title(title).section, VARIANT_SECTION)

    def test_anything_else_falls_back_to_mixed_rather_than_failing(self):
        for title in (
            "Matematika: asosiy bilimlar testi",
            "Tarix, 30 ta savol",
            "",
            "   ",
            "!!!",
        ):
            with self.subTest(title=title):
                parsed = parse_title(title)
                self.assertEqual(parsed.section, MIXED_SECTION)
                self.assertIsNone(parsed.chapter)

    def test_every_apostrophe_spelling_reads_as_the_same_word(self):
        # Bazada kamida uch xil apostrof uchraydi; qolip hammasini tanishi
        # kerak, aks holda bitta to'plam ikkiga bo'linib ketadi.
        sections = {
            parse_title(f"Turkcha fizika masalalari, 5-bo{mark}lim: Bosim").section
            for mark in ("'", "\u2018", "\u2019", "\u02bb")
        }
        self.assertEqual(sections, {"Turkcha fizika masalalari"})


class SlugifyTests(TestCase):
    def test_a_slug_is_safe_for_a_url(self):
        self.assertEqual(slugify("Turkcha fizika masalalari"), "turkcha-fizika-masalalari")
        self.assertEqual(slugify("Aralash bo‘lim"), "aralash-bo-lim")

    def test_a_slug_that_would_be_empty_is_left_to_the_caller(self):
        self.assertEqual(slugify("!!!"), "")


class BuildSectionsTests(TestCase):
    def rows(self):
        return [
            (1, "Geometriya, 7-bob: Uchburchak yuzi (1-test)", 20),
            (2, "Geometriya, 7-bob: Uchburchak yuzi (2-test)", 20),
            (3, "Geometriya, 2-bob: Burchaklar", 18),
            (4, "Matematika: asosiy bilimlar testi", 10),
        ]

    def test_a_collection_becomes_a_chapter_section(self):
        geometriya = build_sections(self.rows())[0]
        self.assertEqual(geometriya.title, "Geometriya")
        self.assertEqual(geometriya.kind, "chapters")
        self.assertEqual(geometriya.chapter_count, 2)
        self.assertEqual(geometriya.test_count, 3)

    def test_chapters_keep_the_textbook_order_not_the_row_order(self):
        geometriya = build_sections(self.rows())[0]
        self.assertEqual([chapter.no for chapter in geometriya.chapters], [2, 7])

    def test_tests_inside_a_chapter_are_numbered_in_order(self):
        chapter = build_sections(self.rows())[0].chapters[1]
        self.assertEqual([test.title for test in chapter.tests], ["1-test", "2-test"])

    def test_mixed_sits_last_however_many_tests_it_has(self):
        rows = self.rows() + [
            (5, "Matematika: murakkab savollar testi", 10),
            (6, "Matematika: mustahkamlash testi", 10),
            (7, "Matematika: yana bir test", 10),
        ]
        sections = build_sections(rows)
        self.assertEqual(sections[-1].title, MIXED_SECTION)
        # Aralash kattaroq bo'lsa ham pastda qoladi.
        self.assertGreater(sections[-1].test_count, sections[0].test_count)

    def test_a_mixed_section_holds_its_tests_directly(self):
        aralash = build_sections(self.rows())[-1]
        self.assertEqual(aralash.kind, "tests")
        self.assertEqual(aralash.chapter_count, 0)
        self.assertEqual([test.id for test in aralash.tests], [4])

    def test_no_test_is_lost_whatever_its_title(self):
        rows = self.rows() + [(9, "", 5), (10, "???", 5)]
        sections = build_sections(rows)
        found = {
            test.id
            for section in sections
            for test in [*section.tests, *(t for c in section.chapters for t in c.tests)]
        }
        self.assertEqual(found, {row[0] for row in rows})

    def test_a_numbered_chapter_gets_no_subtitle(self):
        # "1-test, 2-test" qatorini takrorlash ro'yxatni uzaytiradi, xolos.
        chapter = build_sections(self.rows())[0].chapters[1]
        self.assertIsNone(chapter.subtitle)

    def test_a_chapter_named_after_itself_gets_no_subtitle(self):
        chapter = build_sections([(1, "AYT fizika 2025, 1-modul: Vektorlar", 9)])[0].chapters[0]
        self.assertEqual(chapter.name, "Vektorlar")
        self.assertIsNone(chapter.subtitle)

    def test_a_grade_chapter_lists_what_is_inside_it(self):
        # "7-sinf" o'zi mavzuni aytmaydi, shuning uchun ostki qator kerak.
        sections = build_sections([
            (1, "7-sinf, Jahon tarixi", 30),
            (2, "7-sinf, O‘zbekiston tarixi", 30),
        ])
        chapter = sections[0].chapters[0]
        self.assertEqual(chapter.name, "7-sinf")
        self.assertEqual(chapter.subtitle, "Jahon tarixi, O'zbekiston tarixi")

    def test_a_long_subtitle_is_cut_rather_than_wrapped(self):
        rows = [
            (i, f"7-sinf, Juda uzun mavzu nomi va uning davomi {i}", 10)
            for i in range(1, 4)
        ]
        chapter = build_sections(rows)[0].chapters[0]
        self.assertLessEqual(len(chapter.subtitle), 80)
        self.assertTrue(chapter.subtitle.endswith("..."))

    def test_keys_stay_unique_when_two_names_slug_the_same(self):
        sections = build_sections([
            (1, "Geometriya, 1-bob: Aylana!", 10),
            (2, "Geometriya, 2-bob: Aylana?", 10),
        ])
        keys = [chapter.key for chapter in sections[0].chapters]
        self.assertEqual(len(set(keys)), 2)

    def test_counts_add_up_from_the_tests_themselves(self):
        geometriya = build_sections(self.rows())[0]
        self.assertEqual(
            geometriya.test_count,
            sum(chapter.test_count for chapter in geometriya.chapters),
        )
        self.assertEqual(geometriya.chapters[1].question_count, 40)

    def test_the_order_rows_arrive_in_does_not_change_the_tree(self):
        forward = build_sections(self.rows())
        backward = build_sections(list(reversed(self.rows())))
        self.assertEqual(
            [(s.title, [c.name for c in s.chapters]) for s in forward],
            [(s.title, [c.name for c in s.chapters]) for s in backward],
        )
