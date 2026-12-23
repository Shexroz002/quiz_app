"""PDF'dagi rasm va chizmalarni savolga bog'lash.

Raqamli PDF'da joylashuv eng ishonchli signal: savol raqami, uning ustuni va
vertikal oralig'i matn qatlamidan aniq o'qiladi. Rasm qaysi savolga tegishli
ekanini shu geometriya hal qiladi, modeldan so'ralmaydi -- "A va B nuqtalar
orasidagi sig'imni toping" kabi savol sxemasiz ma'nosiz bo'lsa ham matnida
rasmni umuman tilga olmaydi.

Raster va vektor farqi ham shu yerda yo'qoladi: ikkalasi ham to'rtburchak
bo'yicha render qilinadi, shuning uchun ``page.get_images()`` ko'rmaydigan
vektor chizmalar ham oddiy rasm bo'lib chiqadi.

Skaner qilingan PDF uchun faqat ``_question_spans`` va ``_figure_rects``
boshqacha bo'ladi (OCR + bitmap tahlili); undan keyingi hamma narsa -- kesish,
saqlash, savolga biriktirish, model javobiga ulash -- o'zgarishsiz ishlaydi.
"""

from __future__ import annotations

import logging
import os
import re
from dataclasses import dataclass, field

import fitz
import numpy as np

logger = logging.getLogger(__name__)

#: Bundan kichik to'rtburchak rasm emas: satr ichidagi formula bo'lagi
#: ("15x35") yoki bezak belgisi.
MIN_WIDTH = 45
MIN_HEIGHT = 32

#: Sahifaning yarmidan kattasi -- fon yoki butun sahifa skani.
MAX_PAGE_SHARE = 0.5

#: Sahifa balandligining shunchasidan oshgan vektor to'da -- ustun ramkasi.
FRAME_HEIGHT_SHARE = 0.6

#: Ichiga shundan ko'p matn satri tushsa, bu chizma emas, matnni o'rab turgan
#: ramka.
FRAME_TEXT_LINES = 6

#: Kesishda chetidan qo'shiladigan bo'shliq (punkt).
PADDING = 4

#: Klip renderining sifati.
RENDER_DPI = 200

#: Savol raqamlari x bo'yicha shundan uzoq bo'lsa -- alohida ustun.
COLUMN_GAP = 60

#: Chizmaning hamma rangi shundan och bo'lsa -- suvbelgi yoki fon bezagi.
#: DTM varaqlarida suvbelgi (0.753, 0.753, 0.753) kulrang bilan chiziladi.
FAINT_LEVEL = 0.65

#: Bir xil joyda shuncha betda takrorlangan vektor chizma -- sahifa bezagi
#: (suvbelgi, logotip), savolning rasmi emas.
REPEAT_SHARE = 0.5

#: Model savoli bilan geometrik oraliq gapi shundan ko'p mos kelsa, bir xil
#: savol deb hisoblanadi.
MATCH_THRESHOLD = 0.7

#: Eng yaqin nomzod ikkinchisidan shuncha ajralib turishi shart. Aynan shu
#: talab tasodifiy mosliklarni to'sadi: umumiy so'zlar bilan to'lgan savol
#: bir nechta blokka barobar mos tushadi va hech biriga ulanmaydi.
SCORE_MARGIN = 0.2

#: Shundan ko'p ma'noli so'zi bor savolni oddiy ostona bilan ulash mumkin.
MIN_MATCH_TOKENS = 4

#: Qisqa savol ("vektorning uzunligini toping" -- formulалar matnda yo'q)
#: rad etilmaydi, lekin undan qat'iyroq dalil talab qilinadi: moslik yuqori
#: bo'lishi va ikkinchi nomzoddan sezilarli ajralib turishi shart.
SHORT_THRESHOLD = 0.7
SHORT_MARGIN = 0.3

#: Bundan ham kam so'z qolsa, ulashga asos yo'q.
MIN_SHORT_TOKENS = 2

#: Test varaqlarida har savolda uchraydigan so'zlar. Ular savolni ajratib
#: bermaydi: "Agar ... bo'lsa ... toping" ikki butunlay boshqa savolni ham
#: bir-biriga o'xshatib yuboradi.
STOPWORDS = frozenset({
    "agar", "bolsa", "boladi", "bolgan", "bul", "ning", "uchun", "bilan",
    "toping", "topng", "hisoblang", "korsating", "aniqlang", "qiymatini",
    "qiymati", "teng", "necha", "nechta", "nechaga", "qanday", "qancha",
    "quyidagi", "berilgan", "berilganlardan", "foydalanib", "javobni",
    "javob", "son", "sonini", "ifodani", "ifodaning", "qismini", "qism",
})

_QUESTION_START = re.compile(r"^(\d{1,3})\s*([.)])\s*\S")
_LEADING_NUMBER = re.compile(r"^\s*\d{1,3}\s*[.)]\s*")
_FIRST_OPTION = re.compile(r"\bA\s*[).]\s")
_APOSTROPHES = str.maketrans("", "", "'‘’ʻʼ`'")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


@dataclass(frozen=True)
class FigureBlock:
    """Bitta savolning oralig'i va undan kesib olingan rasmlar."""

    page: int
    number: int
    text: str
    paths: tuple[str, ...]


@dataclass(frozen=True)
class _Mark:
    """Sahifadagi savol raqami belgisi."""

    number: int
    x: float
    y: float
    separator: str


@dataclass
class _Span:
    """Savolning sahifa ichidagi maydoni."""

    page: int
    column: int
    number: int
    top: float
    bottom: float
    rect: fitz.Rect
    paths: list[str] = field(default_factory=list)


def _question_marks(page, separator: str | None = None) -> list[_Mark]:
    """Sahifadagi "12." ko'rinishidagi savol boshlanishlari.

    ``separator`` berilsa, faqat o'sha ajratgichli belgilar qaytariladi:
    savol ichidagi "1)", "2)" ro'yxat bandlari savol boshlanishi emas.
    """
    marks: list[_Mark] = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            text = "".join(span["text"] for span in line["spans"]).strip()
            found = _QUESTION_START.match(text)
            if not found:
                continue
            if separator and found.group(2) != separator:
                continue
            marks.append(
                _Mark(int(found.group(1)), line["bbox"][0], line["bbox"][1],
                      found.group(2))
            )
    return marks


def _dominant_separator(document) -> str | None:
    """Hujjatda savollar nuqta bilan raqamlanganmi yoki qavs bilan."""
    counts: dict[str, int] = {}
    for page in document:
        for mark in _question_marks(page):
            counts[mark.separator] = counts.get(mark.separator, 0) + 1
    return max(counts, key=counts.get) if counts else None


def _rising(marks: list[_Mark]) -> list[_Mark]:
    """Ustun ichida raqam ortib borishi shart.

    Savol matnidagi sanab o'tilgan bandlar ("1)", "2)") orqaga qaytadi;
    variant almashishi esa yangi ustun yoki sahifadan boshlanadi, shuning
    uchun bu qoida ko'p variantli varaqni buzmaydi.
    """
    kept: list[_Mark] = []
    for mark in marks:
        if not kept or mark.number > kept[-1].number:
            kept.append(mark)
    return kept


def _columns(page, marks: list["_Mark"]) -> list[tuple[float, float]]:
    """Ustun chegaralari: savol raqamlari x bo'yicha nechta to'daga bo'linadi."""
    xs = sorted(mark.x for mark in marks)
    if not xs:
        return [(0.0, page.rect.width)]

    groups: list[list[float]] = [[xs[0]]]
    for x in xs[1:]:
        if x - groups[-1][-1] < COLUMN_GAP:
            groups[-1].append(x)
        else:
            groups.append([x])

    starts = [min(group) for group in groups]
    edges = starts + [page.rect.width]
    # Chap chekka biroz kengaytiriladi: rasm savol raqamidan chaproq boshlanishi
    # mumkin.
    return [(edges[i] - 12, edges[i + 1] - 12) for i in range(len(edges) - 1)]


def _text_line_boxes(page) -> list[fitz.Rect]:
    return [
        fitz.Rect(line["bbox"])
        for block in page.get_text("dict")["blocks"]
        if block.get("type") == 0
        for line in block["lines"]
    ]


def _page_spans(page, page_number: int, marks: list[_Mark],
                columns: list[tuple[float, float]]) -> list[_Span]:
    """Sahifadagi savollarning maydonlari, o'qish tartibida."""
    per_column: dict[int, list[_Mark]] = {}
    for mark in marks:
        for index, (x0, x1) in enumerate(columns):
            if x0 <= mark.x < x1:
                per_column.setdefault(index, []).append(mark)
                break

    spans: list[_Span] = []
    for index in sorted(per_column):
        ordered = _rising(sorted(per_column[index], key=lambda m: m.y))
        items = [(mark.y, mark.number) for mark in ordered]
        x0, x1 = columns[index]
        for position, (top, number) in enumerate(items):
            bottom = (
                items[position + 1][0]
                if position + 1 < len(items)
                else page.rect.height
            )
            spans.append(
                _Span(
                    page=page_number,
                    column=index,
                    number=number,
                    top=top,
                    bottom=bottom,
                    rect=fitz.Rect(x0, top, x1, bottom),
                )
            )
    return spans


def _cluster(rects: list[fitz.Rect], gap: float = 12.0) -> list[fitz.Rect]:
    """Yaqin turgan vektor bo'laklarini bitta chizmaga birlashtirish.

    Bog'liqlik tranzitiv bo'lishi shart: A--B va B--C yaqin bo'lsa, uchalasi
    bitta chizma. Shuning uchun har bo'lakni birinchi mos to'daga qo'shib
    qo'ya olmaymiz -- ikki to'dani bog'laydigan chiziq ular ikkalasini ham
    birlashtirishi kerak, aks holda chizma ikkiga bo'linib, biz uning faqat
    bir qismini kesib olamiz.
    """
    parent = list(range(len(rects)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def join(left: int, right: int) -> None:
        left, right = root(left), root(right)
        if left != right:
            parent[right] = left

    # y bo'yicha tartiblab, faqat yaqin bo'lishi mumkin bo'lgan juftlar
    # solishtiriladi: qolganlari baribir uzoq.
    order = sorted(range(len(rects)), key=lambda i: rects[i].y0)
    for position, index in enumerate(order):
        grown = rects[index] + (-gap, -gap, gap, gap)
        for other in order[position + 1:]:
            if rects[other].y0 > rects[index].y1 + gap:
                break
            if grown.intersects(rects[other]):
                join(index, other)

    merged: dict[int, fitz.Rect] = {}
    for index, rect in enumerate(rects):
        key = root(index)
        merged[key] = (merged[key] | rect) if key in merged else +rect

    return list(merged.values())


def _overlaps(rect: fitz.Rect, found: list[fitz.Rect], share: float = 0.8) -> bool:
    """Shu to'rtburchak allaqachon olinganmi.

    ``get_image_rects`` bitta rasmni bir necha marta qaytarishi mumkin, bir
    chizma esa ham raster, ham vektor bo'lib ikki marta tushishi mumkin --
    natijada aynan bir xil kesim ikki nusxada saqlanardi.
    """
    area = abs(rect.get_area())
    if not area:
        return True
    for other in found:
        common = abs((fitz.Rect(rect) & other).get_area())
        if common / area > share or common / max(abs(other.get_area()), 1) > share:
            return True
    return False


def _is_faint(item) -> bool:
    """Chizmada birorta ham quyuq rang yo'qmi.

    Suvbelgi butun betni egallaydi va har savolga tegib ketadi, shuning uchun
    uni rasm deb olsak, savollar chiqindi rasm bilan to'ladi.
    """
    colours = [value for value in (item.get("color"), item.get("fill")) if value]
    if not colours:
        return False  # rang berilmagan -- odatiy qora chiziq
    return all(sum(colour) / len(colour) >= FAINT_LEVEL for colour in colours)


def _figure_rects(page) -> list[fitz.Rect]:
    """Rasm nomzodlari: raster to'rtburchaklar va yirik vektor to'dalar."""
    lines = _text_line_boxes(page)
    page_area = page.rect.width * page.rect.height
    found: list[fitz.Rect] = []

    for image in page.get_images(full=True):
        for rect in page.get_image_rects(image[0]):
            rect = fitz.Rect(rect)
            if rect.width < MIN_WIDTH or rect.height < MIN_HEIGHT:
                continue  # satr ichidagi formula bo'lagi yoki chiziq
            if rect.width * rect.height > page_area * MAX_PAGE_SHARE:
                continue  # fon rasmi
            if _overlaps(rect, found):
                continue  # xuddi shu joy allaqachon olingan
            found.append(rect)

    drawings = [
        fitz.Rect(item["rect"])
        for item in page.get_drawings()
        if item["rect"].width > 8
        and item["rect"].height > 8
        and not _is_faint(item)
    ]
    for cluster in _cluster(drawings):
        if cluster.width < MIN_WIDTH or cluster.height < MIN_HEIGHT:
            continue
        if cluster.height > page.rect.height * FRAME_HEIGHT_SHARE:
            continue  # ustun yoki sahifa ramkasi
        if sum(1 for line in lines if line.intersects(cluster)) > FRAME_TEXT_LINES:
            continue  # matnni o'rab turgan ramka
        # Chizma ko'pincha aralash bo'ladi: bir qismi raster, bir qismi
        # vektor. Ustma-ust tushganini tashlab yuborsak, butun konturni
        # yo'qotib, faqat mayda raster bo'lagini kesib olamiz -- shakl chala
        # chiqadi. Shuning uchun tegib turganlari birlashtiriladi.
        whole = fitz.Rect(cluster)
        apart = []
        for rect in found:
            if whole.intersects(rect):
                whole |= rect
            else:
                apart.append(rect)
        found = apart
        found.append(whole)

    # Shakl uchlaridagi belgilar ("A", "B", "K") ko'pincha alohida mayda
    # rasm bo'lib turadi va o'lcham filtriga ilinmaydi. Ular chizmaning
    # qismi: sohaga tegib tursa, chegara ularni ham qamrab olsin, aks holda
    # shaklning uchlari kesilib qoladi.
    labels = [
        fitz.Rect(rect)
        for image in page.get_images(full=True)
        for rect in page.get_image_rects(image[0])
    ]
    for index, region in enumerate(found):
        grown = fitz.Rect(region)
        for label in labels:
            if grown.intersects(label):
                grown |= label
        found[index] = grown

    return found


def _clip_rect(page, rect: fitz.Rect, lines: list[fitz.Rect]) -> fitz.Rect:
    """Chetiga bo'shliq qo'shish, lekin tepadagi matn satriga kirib ketmasdan."""
    clip = fitz.Rect(rect) + (-PADDING, -PADDING, PADDING, PADDING)

    # Qo'shimcha bo'shliq qo'shni matnga kirib ketmasin -- lekin sohaning
    # o'zini hech qachon kesmasin: chegarani faqat PADDING qisqaradi.
    above = [line.y1 for line in lines if line.y1 <= rect.y0 + 1]
    if above:
        clip.y0 = min(rect.y0, max(clip.y0, max(above) + 1))

    below = [line.y0 for line in lines if line.y0 >= rect.y1 - 1]
    if below:
        clip.y1 = max(rect.y1, min(clip.y1, min(below) - 1))

    return clip & page.rect


def _is_blank(pixmap, threshold: float = 5.0) -> bool:
    """Deyarli bir rangli kesim -- bo'sh joy, saqlashdan ma'no yo'q."""
    try:
        array = np.frombuffer(pixmap.samples, dtype=np.uint8)
    except (ValueError, AttributeError):
        return False
    return bool(array.size) and float(array.var()) < threshold


def _owner(spans: list[_Span], page_number: int, column: int, centre_y: float):
    """Rasm markazi qaysi savolga tegishli.

    Ustunning birinchi savolidan yuqoridagi rasm -- oldingi ustun yoki
    sahifada boshlangan savolniki, chunki savol matni ustun oshib ketgan.
    """
    in_column = [
        span for span in spans if span.page == page_number and span.column == column
    ]
    if not in_column:
        return None

    for span in in_column:
        if span.top - 6 <= centre_y <= span.bottom:
            return span

    first = in_column[0]
    if centre_y < first.top:
        position = next(
            index for index, span in enumerate(spans) if span is first
        )
        previous = spans[position - 1] if position else None

        # Ikki xil holat bir xil ko'rinadi, lekin egasi har xil:
        #   * savol matni ustun oshib ketgan -- rasm o'sha savolniki, va u
        #     doim SHU betda boshlangan;
        #   * bir nechta savolga umumiy shart (matn + chizma), savollar esa
        #     pastda -- bunda oldingi savol oldingi betda qolgan.
        if previous is not None and previous.page == page_number:
            return previous
        return first

    return None


def extract_figures(
    pdf_path: str,
    image_dir: str = "media/quiz/images",
) -> list[FigureBlock]:
    """PDF'dagi rasmlarni kesib saqlaydi va savol oralig'iga biriktiradi.

    Faqat rasmi bor savollar qaytariladi. Egasi topilmagan rasm tashlanadi:
    noto'g'ri savolga qo'yilgan rasm umuman rasmsiz savoldan yomonroq.
    """
    stem = os.path.splitext(os.path.basename(pdf_path))[0]
    out_dir = os.path.join(image_dir, stem)
    os.makedirs(out_dir, exist_ok=True)

    spans: list[_Span] = []

    with fitz.open(pdf_path) as document:
        separator = _dominant_separator(document)
        layout: dict[int, list[tuple[float, float]]] = {}

        for page_number, page in enumerate(document, start=1):
            marks = _question_marks(page, separator)
            columns = _columns(page, marks)
            layout[page_number] = columns
            spans.extend(_page_spans(page, page_number, marks, columns))

        if not spans:
            logger.info("PDF'da savol raqamlari topilmadi: %s", pdf_path)
            return []

        counter = 0
        orphans = 0
        for page_number, page in enumerate(document, start=1):
            columns = layout[page_number]
            lines = _text_line_boxes(page)

            for rect in _figure_rects(page):
                centre_x = (rect.x0 + rect.x1) / 2
                centre_y = (rect.y0 + rect.y1) / 2
                column = next(
                    (
                        index
                        for index, (x0, x1) in enumerate(columns)
                        if x0 <= centre_x < x1
                    ),
                    None,
                )
                if column is None:
                    orphans += 1
                    continue

                span = _owner(spans, page_number, column, centre_y)
                if span is None:
                    orphans += 1
                    continue

                pixmap = page.get_pixmap(
                    clip=_clip_rect(page, rect, lines), dpi=RENDER_DPI
                )
                if _is_blank(pixmap):
                    continue

                counter += 1
                path = os.path.join(out_dir, f"figure_{counter}.png")
                pixmap.save(path)
                span.paths.append(path)

        # Oraliq matni faqat kerak bo'lganda o'qiladi: modelga ulash uchun.
        blocks = []
        for span in spans:
            if not span.paths:
                continue
            page = document[span.page - 1]
            text = " ".join(page.get_text("text", clip=span.rect).split())
            blocks.append(
                FigureBlock(
                    page=span.page,
                    number=span.number,
                    text=text,
                    paths=tuple(span.paths),
                )
            )

    logger.info(
        "PDF rasmlari: %s -> %d savolga %d rasm, %d tasi egasiz",
        os.path.basename(pdf_path),
        len(blocks),
        counter,
        orphans,
    )
    return blocks


def _tokens(text: str) -> set[str]:
    """Taqqoslash uchun so'zlar: apostrof shakllari va formulalar tashlanadi.

    Model savol matnini LaTeX'ga o'giradi ("$I_1$"), PDF matnida esa xom
    belgilar turadi -- shuning uchun faqat harfli so'zlar solishtiriladi.
    """
    cleaned = text.translate(_APOSTROPHES).lower()
    return {
        word
        for word in _WORD.findall(cleaned)
        if len(word) >= 3 and word not in STOPWORDS
    }


def _statement(text: str) -> str:
    """Oraliq matnidan faqat savol gapini olish.

    Oraliqqa variantlar ham, oldingi savolning dumi ham tushadi; ular
    taqqoslashni loyqalashtiradi. Savol gapi raqamdan keyin boshlanib,
    birinchi "A)" da tugaydi.
    """
    stripped = _LEADING_NUMBER.sub("", text)
    option = _FIRST_OPTION.search(stripped)
    return stripped[: option.start()] if option else stripped


def _score(question_tokens: set[str], block_tokens: set[str]) -> float:
    """Qisqaroq tomon ikkinchisining ichiga qanchalik singganini o'lchaydi.

    Ikki tomon uzunligi juda farq qilishi mumkin: model bir nechta savolga
    umumiy shartni har bir savolga qo'shib yozadi, PDF oraliqda esa faqat
    savolning o'zi turadi. Simmetrik o'lchov bunday juftlikni past baholab,
    to'g'ri mosni rad etadi -- shuning uchun kichik tomonning qamrab
    olinishi qaraladi. Tasodifiy yuqori bahodan esa raqib bilan farq
    (SCORE_MARGIN) himoya qiladi.
    """
    smaller = min(len(question_tokens), len(block_tokens))
    if not smaller:
        return 0.0
    return len(question_tokens & block_tokens) / smaller


def match_figures(
    blocks: list[FigureBlock],
    questions: list[dict],
) -> dict[int, list[str]]:
    """Geometrik oraliqlarni model qaytargan savollarga ulaydi.

    Kalit -- ``questions`` ichidagi o'rin. Ulash matn bo'yicha, chunki bitta
    PDF'da bir nechta variant bo'lishi mumkin va bosilgan raqamlar (1..30)
    har variantda qaytadan boshlanadi; matn esa variantni ajratib beradi.
    """
    if not blocks or not questions:
        return {}

    prepared = [_tokens(_statement(block.text)) for block in blocks]
    asked = [_tokens(str(question.get("question", ""))) for question in questions]

    # Barcha juftliklar bir martada baholanadi: biriktirish ikki tomonlama
    # bo'lishi kerak. Savollarni navbat bilan ko'rib chiqsak, "Hosil bo'lgan
    # yangi jismning sirtini toping" o'zidan keyingi "...hajmini toping" dan
    # oldin kelib, rasmni tortib olardi.
    pairs = sorted(
        (
            (_score(asked[q], prepared[b]), q, b)
            for q in range(len(questions))
            for b in range(len(blocks))
            if len(asked[q]) >= MIN_SHORT_TOKENS
        ),
        reverse=True,
    )

    def rival(score: float, question_index: int, block_index: int) -> float:
        """Shu juftlikka eng yaqin raqib: bir xil savol yoki bir xil blok."""
        return max(
            (
                other
                for other, q, b in pairs
                if (q == question_index) != (b == block_index)
            ),
            default=0.0,
        )

    matched: dict[int, list[str]] = {}
    taken_blocks: set[int] = set()

    for score, question_index, block_index in pairs:
        if question_index in matched or block_index in taken_blocks:
            continue

        tokens = asked[question_index]
        threshold = (
            MATCH_THRESHOLD if len(tokens) >= MIN_MATCH_TOKENS else SHORT_THRESHOLD
        )
        margin = SCORE_MARGIN if len(tokens) >= MIN_MATCH_TOKENS else SHORT_MARGIN

        if score < threshold:
            break  # qolganlari bundan ham past

        if score - rival(score, question_index, block_index) < margin:
            continue  # ikkinchi nomzoddan ajralib turmayapti

        matched[question_index] = list(blocks[block_index].paths)
        taken_blocks.add(block_index)

    logger.info(
        "Rasmli savollar: %d tadan %d tasi model javobiga ulandi",
        len(blocks),
        len(matched),
    )
    return matched
