"""Test bazasini fan → to'plam → bob daraxtiga yig'ish.

Tizim testlarining sarlavhasi bir xil qolipda yozilgan va bu qolip ichida
daraxtning hamma darajasi bor:

    Geometriya, 29-bob: Aralash bo'lim (3-test)
    Turkcha fizika masalalari, 55-bo'lim: To'lqin harakati
    AYT fizika 2025, 13-modul: Nyutonning ikkinchi qonuni
    6-sinf, Qadimgi dunyo tarixi (tushish ehtimoli yuqori savollar)
    Tarix, 11-variant (DTM 2023)
    Matematika: asosiy bilimlar testi

Shuning uchun bu yerda yangi ustun ham, migratsiya ham yo'q: daraxt mavjud
sarlavhadan o'qiladi. Bazadagi 198 ta tizim testida tekshirilgan -- bitta
mavzuli 163 ta testning 163 tasida ``questions.topic`` sarlavha ichida
so'zma-so'z uchraydi, ya'ni qolip tasodifiy emas.

Qolipga tushmagan sarlavha xato emas: u "Aralash" bo'limiga tushadi va
ro'yxatda baribir ko'rinadi. Hech bir test yo'qolmaydi.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, Literal

#: O'zbek matnida apostrof bir necha xil belgida yoziladi. Qolipni har biriga
#: alohida yozish o'rniga, taqqoslashdan oldin hammasi bittaga keltiriladi.
_APOSTROPHES = "\u2018\u2019\u02bb\u02bc\u0060\u00b4"
_APOSTROPHE_MAP = {ord(char): "'" for char in _APOSTROPHES}

#: Bob darajasini ataydigan so'zlar. Uchalasi ham bir xil ishlaydi, faqat
#: to'plam mualliflari turlicha atagan.
_CHAPTER_WORDS = ("bob", "bo'lim", "modul")

_CHAPTER = re.compile(
    r"\A(?P<collection>[^,]+?)"
    r",\s*(?P<no>\d{1,4})-(?P<word>" + "|".join(map(re.escape, _CHAPTER_WORDS)) + r")"
    r"\s*:\s*(?P<name>.+?)"
    r"(?:\s*\((?P<test_no>\d{1,3})-test\))?\Z",
    re.IGNORECASE,
)

_GRADE = re.compile(
    r"\A(?P<no>\d{1,2})-sinf\s*,\s*(?P<name>.+?)\Z",
    re.IGNORECASE,
)

_VARIANT = re.compile(
    r"\A(?P<subject>[^,]+?),\s*(?P<no>\d{1,9})-variant\b.*\Z",
    re.IGNORECASE,
)

#: "3-test" -- bob ichidagi tartib raqami. Ostki qatorda bunday nomni
#: takrorlashning ma'nosi yo'q, chunki u ro'yxatda allaqachon ko'rinadi.
_NUMBERED_TEST = re.compile(r"\A\d{1,3}-test\Z", re.IGNORECASE)

GRADE_SECTION = "Sinf bo'yicha"
VARIANT_SECTION = "DTM variantlari"
MIXED_SECTION = "Aralash"

SectionKind = Literal["chapters", "tests"]


def _normalize(text: str) -> str:
    """Apostrofi bir xillashtirilgan, bo'sh joyi qisqartirilgan matn."""
    folded = unicodedata.normalize("NFC", text).translate(_APOSTROPHE_MAP)
    return re.sub(r"\s+", " ", folded).strip()


def slugify(text: str) -> str:
    """URL va React `key` uchun xavfsiz qisqa belgi.

    O'zbek harflari lotin asosida, shuning uchun NFKD ajratmasi aksar
    diakritikani yo'qotadi; qolgani chiziqchaga aylanadi. Natija bo'sh
    chiqsa -- masalan sarlavha faqat belgidan iborat bo'lsa -- chaqiruvchi
    o'zi zaxira qiymat beradi.
    """
    plain = unicodedata.normalize("NFKD", _normalize(text).lower())
    plain = plain.encode("ascii", "ignore").decode("ascii")
    return re.sub(r"-{2,}", "-", re.sub(r"[^a-z0-9]+", "-", plain)).strip("-")


@dataclass(frozen=True)
class ParsedTitle:
    """Sarlavhadan o'qilgan daraxt o'rni."""

    section: str
    #: Bo'lim ichidagi bob. ``None`` bo'lsa test to'g'ridan-to'g'ri bo'limda.
    chapter: str | None = None
    chapter_no: int | None = None
    #: Bob ichidagi tartib: "(2-test)".
    test_no: int | None = None
    #: Bobga tushmagan test uchun ko'rsatiladigan nom.
    label: str | None = None


def parse_title(title: str) -> ParsedTitle:
    """Bitta sarlavhani daraxt o'rniga aylantiradi.

    Qolipga tushmasa -- "Aralash" bo'limi. Bu yagona zaxira yo'l, shuning
    uchun funksiya hech qachon xato ko'tarmaydi.
    """
    text = _normalize(title or "")

    chapter = _CHAPTER.match(text)
    if chapter is not None:
        name = _normalize(chapter["name"])
        test_no = int(chapter["test_no"]) if chapter["test_no"] else None
        return ParsedTitle(
            section=_normalize(chapter["collection"]),
            chapter=name,
            chapter_no=int(chapter["no"]),
            test_no=test_no,
            # Bob ichida sarlavhani to'liq takrorlashning ma'nosi yo'q: bob
            # nomi allaqachon tepada turadi. Bir nechta test bo'lsa ular
            # "1-test, 2-test", bittagina bo'lsa bobning o'z nomi.
            label=f"{test_no}-test" if test_no else name,
        )

    grade = _GRADE.match(text)
    if grade is not None:
        return ParsedTitle(
            section=GRADE_SECTION,
            chapter=f"{int(grade['no'])}-sinf",
            chapter_no=int(grade["no"]),
            label=_normalize(grade["name"]),
        )

    if _VARIANT.match(text) is not None:
        return ParsedTitle(section=VARIANT_SECTION, label=text)

    return ParsedTitle(section=MIXED_SECTION, label=text)


@dataclass
class CatalogTest:
    id: int
    title: str
    question_count: int
    #: Bob ichidagi tartib raqami; qolipda bo'lmasa ``None``.
    test_no: int | None = None


@dataclass
class CatalogChapter:
    key: str
    name: str
    no: int | None
    #: Bob ichidagi testlarning nomlari -- ro'yxatda ikkinchi qator bo'lib
    #: chiqadi. Bobning o'zi mavzuni aytib tursa, bo'sh qoladi.
    subtitle: str | None
    tests: list[CatalogTest] = field(default_factory=list)

    @property
    def test_count(self) -> int:
        return len(self.tests)

    @property
    def question_count(self) -> int:
        return sum(test.question_count for test in self.tests)


@dataclass
class CatalogSection:
    key: str
    title: str
    kind: SectionKind
    chapters: list[CatalogChapter] = field(default_factory=list)
    tests: list[CatalogTest] = field(default_factory=list)

    @property
    def test_count(self) -> int:
        return len(self.tests) + sum(chapter.test_count for chapter in self.chapters)

    @property
    def chapter_count(self) -> int:
        return len(self.chapters)


#: Oxirgi ikki bo'lim har doim pastda turadi: ular "qolgani" degani, shuning
#: uchun to'plamlardan oldin chiqsa ro'yxat boshi chalg'itadi.
_TRAILING_SECTIONS = (VARIANT_SECTION, MIXED_SECTION)


def _section_sort_key(section: CatalogSection) -> tuple[int, int, str]:
    try:
        trailing = _TRAILING_SECTIONS.index(section.title) + 1
    except ValueError:
        trailing = 0
    # Kattaroq to'plam yuqorida: foydalanuvchi ko'pincha o'shani qidiradi.
    return (trailing, -section.test_count, section.title)


def _chapter_sort_key(chapter: CatalogChapter) -> tuple[int, int, str]:
    # Raqamsiz bob oxirida; qolgani bob tartibida -- bu darslik tartibi.
    return (1 if chapter.no is None else 0, chapter.no or 0, chapter.name)


def _subtitle_for(chapter: CatalogChapter) -> str | None:
    """Bob ostidagi qator: testlar nomi, faqat yangilik qo'shsa.

    "6-sinf" kabi bob o'zi mavzuni aytmaydi, shuning uchun ostida nimalar
    borligi ko'rsatiladi. "Uchburchak yuzi" kabi bobda esa testlar "1-test,
    2-test" deb ataladi yoki bobning o'z nomini takrorlaydi -- ikkala holda
    ham qator ortiqcha.
    """
    labels: list[str] = []
    for test in chapter.tests:
        label = test.title
        if not label or label == chapter.name or label in labels:
            continue
        if _NUMBERED_TEST.match(label):
            continue
        labels.append(label)
    if not labels:
        return None
    joined = ", ".join(labels[:3])
    return joined if len(joined) <= 80 else f"{joined[:77]}..."


def build_sections(rows: Iterable[tuple[int, str, int]]) -> list[CatalogSection]:
    """``(quiz_id, title, question_count)`` qatorlaridan bo'limlar daraxti.

    Qatorlar tartibi natijaga ta'sir qilmaydi -- saralash shu yerda.
    """
    sections: dict[str, CatalogSection] = {}
    chapters: dict[tuple[str, str], CatalogChapter] = {}
    #: Bir xil slug ikki xil nomga tushib qolmasligi uchun: "1-bob" va "1 bob"
    #: bitta slug beradi, lekin bular boshqa bob.
    used_keys: dict[str, int] = {}

    def unique_key(prefix: str, name: str) -> str:
        base = slugify(name) or "boshqa"
        candidate = f"{prefix}{base}" if prefix else base
        seen = used_keys.get(candidate)
        if seen is None:
            used_keys[candidate] = 1
            return candidate
        used_keys[candidate] = seen + 1
        return f"{candidate}-{seen + 1}"

    for quiz_id, title, question_count in rows:
        parsed = parse_title(title)
        section = sections.get(parsed.section)
        if section is None:
            section = CatalogSection(
                key=unique_key("", parsed.section),
                title=parsed.section,
                # Bo'limning turi birinchi testiga qarab belgilanadi va
                # keyinroq bob kelsa ko'tariladi -- pastdagi shartga qarang.
                kind="tests",
            )
            sections[parsed.section] = section

        test = CatalogTest(
            id=quiz_id,
            title=parsed.label or _normalize(title),
            question_count=question_count,
            test_no=parsed.test_no,
        )

        if parsed.chapter is None:
            section.tests.append(test)
            continue

        section.kind = "chapters"
        chapter = chapters.get((parsed.section, parsed.chapter))
        if chapter is None:
            chapter = CatalogChapter(
                key=unique_key(f"{section.key}--", parsed.chapter),
                name=parsed.chapter,
                no=parsed.chapter_no,
                subtitle=None,
            )
            chapters[(parsed.section, parsed.chapter)] = chapter
            section.chapters.append(chapter)
        # Bir bobda bir necha test bo'lsa, birinchisining raqami bobniki
        # bo'lib qoladi: "7-bob" ikki marta uchrasa ham bitta bob.
        if chapter.no is None:
            chapter.no = parsed.chapter_no
        chapter.tests.append(test)

    ordered = sorted(sections.values(), key=_section_sort_key)
    for section in ordered:
        section.chapters.sort(key=_chapter_sort_key)
        section.tests.sort(key=lambda test: test.title)
        for chapter in section.chapters:
            chapter.tests.sort(
                key=lambda test: (test.test_no is None, test.test_no or 0, test.title)
            )
            chapter.subtitle = _subtitle_for(chapter)
    return ordered
