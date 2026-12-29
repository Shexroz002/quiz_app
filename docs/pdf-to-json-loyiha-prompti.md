# PDF → JSON loyihasi uchun prompt

> Bu matnni yangi, bo'sh papkada Claude Code'ga bering — u o'sha yerda shu ish
> maydonini quradi.
>
> Bu **ilova emas**. Server, API kaliti, veb-interfeys yo'q. Bu Claude Code
> ishlaydigan papka: siz chatga PDF yo'lini tashlaysiz, Claude uni o'zi o'qiydi
> va natijani fayllarga yozadi.
>
> JSON sxemasi o'ylab topilmagan — u EduNova'ning mavjud `save_quiz_from_json`
> funksiyasidan olingan, shuning uchun chiqqan fayl bazaga to'g'ridan-to'g'ri
> tushadi.

---

## PROMPT BOSHLANADI

Sen bu papkada ish maydoni qurasan. Noaniq joy bo'lsa, taxmin qilma — so'ra.

### Bu nima

Men senga chatda **PDF fayl yo'lini** yoki **PDF'lar turgan papka yo'lini**
beraman. Sen har bir PDF'ni testga aylantirib, natijani ikki joyga yozasan:

```
quiz_json/
  quiz_json.json      ← ro'yxat. Har bir PDF -- bitta obyekt, ketma-ket qo'shiladi
quiz_image/
  a3f1c9e240b17d58.png   ← chizmalar, nomi kontent xeshi
  7b2e4d1a8c0f3952.png
scripts/
  extract_images.py   ← PDF'dan rasm kesadi va savolga ulaydi
  append_quiz.py      ← tayyor testni ro'yxatga qo'shadi
  validate.py         ← quiz_json.json ni tekshiradi
CLAUDE.md             ← har sessiyada o'qiladigan ish tartibi
```

**Muhim:** `quiz_json.json` har safar **qo'shiladi**, qaytadan yozilmaydi.
Birinchi PDF — ro'yxatda bitta obyekt, o'ninchisidan keyin — o'nta.

### Faqat raqamli PDF

Kiradigan fayllar **raqamli** PDF bo'ladi — Word yoki shunga o'xshash
dasturdan chiqqan, matn qatlami to'liq, chizmalar alohida obyekt. Skanerlangan
varaq kelmaydi.

Bu ishni ancha osonlashtiradi: rasmlar allaqachon ajratilgan holda turadi va
matn qatlami savol chegaralarini aniq beradi. OCR, tasvir tahlili,
piksel-darajadagi ish — hech biri kerak emas.

Lekin **tekshirib qo'y**: `extract_images.py` matn qatlami bo'sh yoki juda
siyrak PDF ko'rsa, ishni davom ettirmasin, aniq xabar bilan to'xtasin
("matn qatlami yo'q, skanerlangan bo'lishi mumkin"). Jim turib bo'sh natija
chiqargandan ko'ra, rad etgani yaxshi.

### Kim nima qiladi

Ish ikkiga bo'linadi, va chegarasi aniq:

**Sen (Claude) PDF'ni o'z ko'zing bilan o'qiysan.** Savol matni, variantlar,
to'g'ri javob, mavzu — bularni sen aniqlaysan. Hech qanday API chaqirilmaydi,
hech qanday kalit kerak emas. PDF'ni `Read` bilan ochasan va ko'rasan.

**Python faqat geometriya bilan ishlaydi.** Rasmlarni PDF'dan kesib olish,
ularni savol raqamiga ulash, faylga xesh nomi berish, JSON'ni ro'yxatga
qo'shish, tekshirish. Skriptlar **hech qachon** model chaqirmaydi.

### Bitta PDF uchun ish tartibi

Men PDF yo'lini bersam, shu ketma-ketlikni bajar:

**1. Takror emasligini tekshir.**
`python scripts/append_quiz.py --check <pdf>` PDF'ning SHA-256 ini olib,
`quiz_json.json` da shunday `source_sha256` borligini aytadi. Bo'lsa — menga
ayt va to'xta. Men `--force` desam, qaytadan qil.

**2. Rasmlarni ajrat.**
`python scripts/extract_images.py <pdf>` ni yugurtir. U rasmlarni
`quiz_image/` ga yozadi va stdout'ga manifest beradi:

```json
[{"code": "a3f1c9e240b17d58.png", "page": 1, "question": 3}]
```

`question` — skript matn qatlamidan topgan savol raqami. Egasi aniqlanmagan
rasm manifestga `"question": null` bilan tushadi.

**3. PDF'ni o'zing o'qi.** `Read` bilan och va hamma savolni ko'r.

**4. Manifestni tekshir.** Skript geometriyaga qarab ulagan, sen esa savolni
ko'rib turibsan. Mos kelmasa — **sening qaroring ustun**, lekin buni
hisobotda ayt, chunki bu skriptdagi muammoga ishora bo'lishi mumkin.

`"question": null` bo'lgan rasmni o'zing joylashtir. Qaysi savolniki ekani
baribir aniq bo'lmasa — **tashla**. Noto'g'ri savolga qo'yilgan rasm umuman
rasmsiz savoldan yomonroq, chunki o'quvchi boshqa savolning chizmasiga qarab
yechishga urinadi.

**5. Bitta testni vaqtinchalik faylga yoz**, keyin
`python scripts/append_quiz.py <pdf> <vaqtinchalik.json>` bilan ro'yxatga
qo'sh. `quiz_json.json` ni qo'lda tahrirlama — ro'yxat o'sgani sari bu
xatoga olib keladi va bejiz token sarflaydi.

**6. Tekshir.** `python scripts/validate.py`. Yiqilsa, tuzat.

**7. Menga qisqa hisobot ber:** nechta savol, nechta rasm, qaysi savollar
chizmasiz qoldi, manifest bilan qayerda rozi bo'lmading, nimadan
shubhalanding.

Papka berilsa, ichidagi har bir PDF uchun shu tartibni takrorla va oxirida
umumiy jadval ber.

### quiz_json.json ichidagi obyekt

Har bir PDF uchun ro'yxatga **aynan shu shaklda** bitta obyekt qo'shiladi:

```json
{
  "source_file": "aylana.pdf",
  "source_sha256": "d4e5f6...",
  "created_at": "2026-12-28T15:40:00+05:00",
  "quiz_title": "string",
  "subject": "string",
  "description": "string, o'zbekcha, 235 belgigacha",
  "questions": [
    {
      "id": 1,
      "question": "string",
      "images": ["a3f1c9e240b17d58.png"],
      "subject": "string",
      "table_markdown": "string",
      "options": [
        {"id": "A", "text": "string", "is_correct": false},
        {"id": "B", "text": "string", "is_correct": true}
      ],
      "meta": {"difficulty": "string", "topic": "string"}
    }
  ]
}
```

Birinchi uchta maydon — manba belgisi, takrorlanishni ushlash uchun.
Qolgani — EduNova kutadigan shakl, o'zgartirma.

Har savolda yettita maydonning hammasi bo'lishi shart. Qiymat topilmasa:
matnga `""`, ro'yxatga `[]`. Maydonni tashlab ketma.

### subject — faqat shu sakkiztadan biri

Harfma-harf, tarjimasiz:

```
Matematika
Fizika
Kimyo
Biologiya
Tarix
Geografiya
Ona tili va adabiyoti
Ingliz tili
```

Yangi fan o'ylab topma. Manba aniq mos kelmasa — eng yaqinini tanla.
`subject` ildizda ham, har savolda ham qo'yiladi. Aniqroq mavzu ("Algebra",
"Mexanika") `meta.topic` ga yoziladi.

### Savol qoidalari

1. PDF'dagi **hamma** savolni ol, asl tilini saqla.
2. `id` — 1 dan boshlanadi, o'sadi, takrorlanmaydi. Har PDF'da qaytadan 1 dan.
3. `description` o'zbekcha, 235 belgidan oshmasin.
4. Savol ichidagi jadvalni Markdown qilib `table_markdown` ga yoz.
5. To'g'ri javobda `is_correct: true`, qolganlarida `false`.
   **Avval varaqning o'z javoblar kalitini qidir** — oxirgi betdagi yoki
   savollardan keyingi "1-A 2-B 3-D" ko'rinishidagi qator yoki jadval.
   Kalit bo'lsa, u hal qiladi — o'z hisobing boshqacha chiqsa ham.
   Kalit bo'lmasa, savolni o'zing yech.
   Hammasini `false` qoldirish faqat savolga umuman javob berib bo'lmasa
   (chizma yo'q, matn o'rtasidan uzilgan). Bunday savolni hisobotda ayt.
6. `meta` o'zbekcha: qiyinlik va mavzu.
7. Matematika, fizika va kimyo formulalarini **LaTeX** qilib `$...$` ichiga
   yoz: `$E=mc^2$`, `$\frac{a}{b}$`, `$\sqrt{x}$`, `$\pi$`. Oddiy matn bilan
   taqlid qilma. JSON'da har teskari chiziqni ekranla — chiqishda yolg'iz
   teskari chiziq har doim xato.

### Rasmlar

**Nom — kontent xeshi.** Fayl baytlaridan SHA-256, birinchi 16 ta belgisi:
`a3f1c9e240b17d58.png`.

Nega tasodifiy UUID emas: bir xil chizma ikki PDF'da uchrasa, bir xil nom
oladi va ikki marta saqlanmaydi. Qayta yugurtirsang natija bir xil chiqadi.

**JSON'da faqat nom turadi**, yo'l emas: `"images": ["a3f1c9e240b17d58.png"]`.
Yuklovchi tomon papkani qayerga qo'yishini o'zi biladi.

**Chizmasi yo'q savolda `"images": []`.** Bo'sh ro'yxat — to'g'ri javob.
"[image_1]" kabi o'rin egallovchi matn **yozma**: ortida fayl yo'q nom bazaga
tushsa, testda buzuq rasm ko'rinadi.

### extract_images.py nima qiladi

PyMuPDF (`fitz`) bilan, uch qadam:

**1. Savol chegaralarini matn qatlamidan top.**
Har betda "12." yoki "12)" ko'rinishidagi savol boshlanishlarini qidir. Qaysi
ajratgich ko'p ishlatilgan bo'lsa, o'shani tanla va faqat shuni hisobga ol —
savol ichidagi "1)", "2)" ro'yxat bandlari savol boshlanishi emas.

Ikki ustunli varaqni ham hisobga ol: savol raqamlarining gorizontal
joylashuvidan ustunlarni aniqla, oraliqlar ustun ichida sanalsin.

Bitta PDF'da bir nechta variant bo'lishi mumkin ("1-variant", "2-variant"), va
unda bosilgan raqamlar qaytadan 1 dan boshlanadi. Shuning uchun ustun ichida
raqam **ortib borishi** shart — kamaygan joyda yangi variant boshlangan deb
hisobla.

**2. Rasmlarni ol va oraliqqa ulash.**
`get_images` va `get_image_rects` bilan har betdagi rasm obyektlarini va
ularning koordinatasini ol. Juda kichiklarini tashla (satr ichidagi formula
bo'lagi), betning yarmidan kattalarini ham (ramka yoki fon). Rasm markazi
qaysi savol oralig'iga tushsa — o'sha savolniki.

Vektor chizmalarni ham ol: ular `get_images` ga tushmaydi, shuning uchun
to'rtburchak bo'yicha render qilinadi. Shunda raster va vektor farqi yo'qoladi.

**3. PNG qilib `quiz_image/` ga yoz**, nomi kontent xeshi, manifestni
stdout'ga JSON qilib chiqar.

Egasi topilmagan rasm manifestga `"question": null` bilan tushsin — tashlab
yuborma, men o'zim joylashtirishim mumkin.

### append_quiz.py nima qiladi

- `--check <pdf>`: PDF xeshini hisoblab, ro'yxatda borligini aytadi, hech
  narsa yozmaydi.
- `<pdf> <quiz.json>`: `source_file`, `source_sha256`, `created_at` ni o'zi
  qo'shib, obyektni `quiz_json.json` ro'yxatining oxiriga qo'yadi.
- Xesh allaqachon bo'lsa, `--force` siz **rad etadi**.
- Yozish **atomik**: vaqtinchalik faylga yozib, keyin almashtiradi. Yarim
  yozilgan `quiz_json.json` butun arxivni yo'q qiladi.
- Fayl yo'q bo'lsa, bo'sh ro'yxat (`[]`) dan boshlaydi.

### validate.py nima tekshiradi

`quiz_json.json` ni o'qib:

- Ildiz **ro'yxat** mi
- Har obyektda sxemadagi maydonlar bormi, savollarda yettitasi joyidami
- `subject` sakkiztadan birimi — ildizda ham, har savolda ham
- `id` lar har test ichida 1 dan boshlanib takrorlanmaydimi
- Har savolda kamida ikkita variant bormi
- Har savolda **bitta** `is_correct: true` bormi (nolta — ogohlantirish,
  ikkita — xato)
- `images` dagi har nom uchun `quiz_image/` da fayl bormi
- `quiz_image/` da hech qaysi testda tilga olinmagan ortiqcha fayl bormi
- `source_sha256` takrorlanmaganmi
- LaTeX ichidagi teskari chiziqlar to'g'ri ekranlanganmi

Xato topilsa, **qaysi test, qaysi savol** ekanini ayt. "Validation failed"
degan xabar foydasiz.

### CLAUDE.md

Yuqoridagi ish tartibini `CLAUDE.md` ga yoz, chunki har yangi sessiyada
qaytadan tushuntirishim kerak bo'lmasin. Ichida bo'lsin: papka tuzilishi,
bitta PDF uchun yetti qadam, JSON sxemasi, sakkizta fan, "faqat raqamli PDF"
qoidasi va "skriptlar hech qachon model chaqirmaydi" qoidasi.

### Nimalarga ehtiyot bo'l

- **Yarim natija yozma.** Tekshiruv yiqilsa yoki ishonching bo'lmasa,
  `quiz_json.json` ga qo'shma. Yarim test bazaga tushgandan ko'ra umuman
  tushmagani yaxshi.
- **`quiz_json.json` ni qo'lda tahrirlama.** Faqat `append_quiz.py` orqali.
- **Xatoni yutma.** Rasm ulash yiqilsa — `null` qo'y, men hal qilaman. Savol
  o'qish yiqilsa — to'xta va menga ayt.
- **Ishonchsiz joyni ayt.** Javoblar kaliti topilmasa, savol chala bo'lsa,
  manifest bilan rozi bo'lmasang — hisobotda yoz. Jimgina taxmin qilma.
- **Katta PDF.** Varaq 60 savol va 10 betgacha bo'lishi kutiladi. Kattasini
  ko'rsang, menga ayt — bo'lib berishim mumkin.

### Qanday qurilsin

- **Python 3.11+**
- **PyMuPDF (`fitz`)** — yagona haqiqiy bog'liqlik
- **Anthropic SDK kerak emas** — model chaqiruvi yo'q
- Tasvir tahlili kutubxonalari (numpy, Pillow, OCR) **kerak emas** — raqamli
  PDF'da rasmlar allaqachon ajratilgan
- `requirements.txt` va qisqa `README.md` yoz

### Testlar

Har bir skript uchun test yoz. Fixture sifatida haqiqiy test varag'ini
repozitoriyga **qo'yma** — mualliflik huquqi va fayl hajmi. Sintetik PDF yasa:
PyMuPDF'ning o'zi matn yozish va to'rtburchak chizish imkonini beradi, shuning
uchun "savol raqami, matn, rasm" shaklidagi varaqni kodda qurish mumkin.

Qamrovi bo'lsin: bitta ustun, ikki ustun, bir nechta variant (raqam qaytadan
1 dan boshlanadi), egasiz rasm, juda kichik rasm (tashlanishi kerak), butun
betni egallagan rasm (tashlanishi kerak), matn qatlami yo'q PDF (rad etilishi
kerak).

`append_quiz.py` uchun alohida: bo'sh ro'yxatdan boshlash, ketma-ket qo'shish,
takrorni rad etish, va yozish o'rtasida uzilsa eski fayl buzilmasligi.

## PROMPT TUGADI

---

## Keyin EduNova tomonida nima qilish kerak

Ish maydoni `quiz_json.json` va `quiz_image/` chiqaradi. Ularni qabul qilish
uchun EduNova'da kichik ish qoladi:

**1. Yuklash nuqtasi.** `quiz_json.json` va rasmlar papkasini qabul qiladigan
endpoint. Ro'yxatdagi har bir obyekt — alohida test.

**2. Nom → yo'l xaritasi — bu yerda tuzoq bor.** Hozirgi `save_quiz_from_json`
([quiz_service.py:89](../app/services/quiz/quiz_service.py#L89)) `images`
ichidagi qiymat `http://` yoki `https://` bilan boshlanmasa, uni **jimgina
tashlab yuboradi** ([quiz_service.py:150](../app/services/quiz/quiz_service.py#L150)).
Ya'ni `a3f1c9e240b17d58.png` shundayligicha o'tmaydi — rasmlar yo'qoladi va
xato ham chiqmaydi.

Yechim: yuklovchi kod rasmlarni `media/` ga ko'chirib, JSON'dagi nomlarni
saqlangan yo'lga almashtirsin, keyin `save_quiz_from_json` ga bersin.
Importerga tegish shart emas.

**3. `quiz_generate_type`.** Hozir `PDF`, `AI_GENERATE`, `MANUAL`,
`UNDEFINED` bor ([quiz.py:7](../app/models/quiz/quiz.py#L7)). Yuklangan test
uchun `PDF` yetadi.

---

## Qayta ishlatsa bo'ladigan kod

`extract_images.py` ning deyarli hammasi EduNova'da tayyor:
[figures.py](../app/services/pdf/figures.py) — 641 qator, aynan shu ishni
qiladi (savol chegaralarini matn qatlamidan topish, ustunlar, bir nechta
variant, rasmni oraliqqa ulash, o'lcham filtrlari, vektor chizmalar).

Uni nusxalab, kerakmas qismlarini olib tashlash eng tez yo'l. Faqat chiqish
shakli boshqacha: `figures.py` `FigureBlock` qaytaradi, yangi skript esa
manifest JSON chiqarishi kerak.

Qolganlari:

| Nima | Qayerda |
|---|---|
| Fanlar ro'yxati | [subjects.py](../app/services/ai/subjects.py) |
| Savol qoidalarining asl matni | [promt.py](../app/services/ai/promt.py) |
