from __future__ import annotations

import asyncio
import base64
import json
import os
from typing import Any, Optional

import anthropic
from anthropic import AsyncAnthropic

from app.services.ai.base import (
    AIProvider,
    AIQuizParseRequest,
    AIQuizParseResult,
    ProgressCb,
)

# Claude PDF ni so'rov ichida base64 ko'rinishida oladi va 32 MB dan katta
# so'rovni rad etadi -- fayl yuborilmasdan oldin tekshiriladi.
MAX_PDF_BYTES = 32 * 1024 * 1024

RETRYABLE_STATUS_CODES = {
    408,
    409,
    429,
    500,
    502,
    503,
    504,
}


def _as_json_schema(schema: dict) -> dict:
    """Loyihadagi sxemani Claude kutadigan JSON Schema ko'rinishiga keltiradi.

    Ikkita farq bor: Gemini sxemasi tip nomlarini katta harfda yozadi
    ("OBJECT"), Claude esa standart JSON Schema kutadi; va structured output
    har bir obyektda ``additionalProperties: false`` bo'lishini talab qiladi.
    Shuning uchun sxema shu yerda normallashtiriladi -- umumiy sxema fayliga
    tegilmaydi, ya'ni Gemini va Mistral avvalgidek ishlayveradi.
    """

    if isinstance(schema, dict):
        node: dict[str, Any] = {}

        for key, value in schema.items():
            if key == "type" and isinstance(value, str):
                node[key] = value.lower()
            else:
                node[key] = _as_json_schema(value)

        if node.get("type") == "object" and "properties" in node:
            node.setdefault("additionalProperties", False)

        return node

    if isinstance(schema, list):
        return [_as_json_schema(item) for item in schema]

    return schema


class AnthropicProvider(AIProvider):
    name = "anthropic"

    def __init__(
            self,
            *,
            api_key: str,
            model: str = "claude-opus-5-5",
            request_timeout_sec: int = 120,
            max_retries: int = 3,
            effort: str | None = "medium",
            max_output_tokens: int = 32000,
            logger,
    ):
        # SDK o'zi ham tarmoq xatolari va 429/5xx larni qayta urinadi; bu yerdagi
        # tsikl esa JSON buzilgan yoki javob bo'sh kelgan holatlar uchun --
        # Mistral provayderidagi bilan bir xil tartib.
        self.client = AsyncAnthropic(
            api_key=api_key,
            timeout=request_timeout_sec,
        )
        self.model = model
        self.max_retries = max_retries
        self.effort = effort
        self.max_output_tokens = max_output_tokens
        self.logger = logger

    # ------------------------------------------------------------------
    # So'rov tayyorlash
    # ------------------------------------------------------------------

    def _output_config(self, schema: dict | None) -> dict[str, Any] | None:
        """Javob shaklini va o'ylash chuqurligini belgilaydi.

        ``format`` berilganda Claude faqat shu sxemaga mos JSON qaytaradi,
        ya'ni javobni "```json" kabi o'ramlardan tozalash kerak emas.
        """

        config: dict[str, Any] = {}

        if schema:
            config["format"] = {
                "type": "json_schema",
                "schema": _as_json_schema(schema),
            }

        if self.effort:
            config["effort"] = self.effort

        return config or None

    async def _complete(
            self,
            *,
            content: list[dict],
            schema: dict | None,
            timeout_sec: int,
    ):
        """Bitta so'rov. Javob uzun bo'lishi mumkin (30 ta savol), shuning uchun
        streaming ishlatiladi -- aks holda HTTP timeout'ga urilib qolishi mumkin."""

        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": self.max_output_tokens,
            "messages": [{"role": "user", "content": content}],
        }

        output_config = self._output_config(schema)

        if output_config:
            kwargs["output_config"] = output_config

        async def run():
            async with self.client.messages.stream(**kwargs) as stream:
                return await stream.get_final_message()

        return await asyncio.wait_for(run(), timeout=timeout_sec)

    @staticmethod
    def _response_text(message) -> str:
        """Javobning matnli qismi. Model o'ylash bloklarini ham qaytarishi
        mumkin, shuning uchun blok turi tekshiriladi."""

        for block in message.content:
            if block.type == "text":
                return block.text

        return ""

    def _check_stop_reason(self, message) -> None:
        stop_reason = getattr(message, "stop_reason", None)

        if stop_reason == "refusal":
            details = getattr(message, "stop_details", None)
            category = getattr(details, "category", None)

            self.logger.warning(
                "Anthropic refused the request. category=%s",
                category,
            )

            raise ValueError(
                "AI bu so'rovga javob berishdan bosh tortdi."
            )

        if stop_reason == "max_tokens":
            # Yarmida uzilgan JSON baribir parse bo'lmaydi; aniq xato aytamiz.
            # Foydalanuvchi PDF yuklagan, savol sonini u tanlamaydi -- qila
            # oladigan yagona ishi faylni kichraytirish.
            self.logger.warning(
                "Anthropic hit max_tokens=%s; javob uzilib qoldi",
                self.max_output_tokens,
            )
            raise ValueError(
                "PDF juda katta: AI javobi chegaraga yetdi. "
                "Faylni qismlarga bo'lib yuklang."
            )

    def _is_retryable_error(self, exc: Exception) -> bool:
        if isinstance(exc, (asyncio.TimeoutError, anthropic.APIConnectionError)):
            return True

        status_code = getattr(exc, "status_code", None)

        return status_code in RETRYABLE_STATUS_CODES

    # ------------------------------------------------------------------
    # Umumiy tsikl: ikkala ommaviy metod ham shu yerga tayanadi
    # ------------------------------------------------------------------

    async def _parse_with_retries(
            self,
            *,
            content: list[dict],
            req: AIQuizParseRequest,
            timeout_sec: int,
            progress: Optional[ProgressCb],
            start_percent: int,
            stage_message: str,
    ) -> AIQuizParseResult:

        raw_text: str | None = None

        for attempt in range(1, self.max_retries + 1):

            try:

                if progress:
                    if attempt == 1:
                        await progress(start_percent, stage_message, "")
                    else:
                        await progress(
                            min(start_percent + attempt * 8, 75),
                            f"AI qayta urinmoqda ({attempt}/{self.max_retries})",
                            "",
                        )

                self.logger.info(
                    "Anthropic request. attempt=%d/%d model=%s",
                    attempt,
                    self.max_retries,
                    self.model,
                )

                message = await self._complete(
                    content=content,
                    schema=req.schema,
                    timeout_sec=timeout_sec,
                )

                self._check_stop_reason(message)

                raw_text = self._response_text(message)

                if not raw_text or not raw_text.strip():
                    raise ValueError("AI bo'sh javob qaytardi")

                data = json.loads(raw_text)

                if progress:
                    await progress(80, "AI javobi olindi", "")

                usage = getattr(message, "usage", None)

                self.logger.info(
                    "Anthropic request completed. model=%s input_tokens=%s output_tokens=%s",
                    getattr(message, "model", self.model),
                    getattr(usage, "input_tokens", None),
                    getattr(usage, "output_tokens", None),
                )

                return AIQuizParseResult(
                    data=data,
                    raw_text=raw_text,
                    provider=self.name,
                    model=getattr(message, "model", self.model),
                )

            # ---------------------------------------------------------
            # Buzuq JSON
            # ---------------------------------------------------------

            except json.JSONDecodeError as e:

                self.logger.warning(
                    "Anthropic JSON parsing failed. attempt=%d/%d "
                    "line=%s column=%s raw=%r",
                    attempt,
                    self.max_retries,
                    e.lineno,
                    e.colno,
                    raw_text,
                    exc_info=True,
                )

                if attempt == self.max_retries:

                    if progress:
                        await progress(
                            100,
                            "",
                            "AI JSON formatdagi to'g'ri javob qaytarmadi",
                        )

                    raise ValueError(
                        f"Anthropic JSON parsing error: {e.msg} "
                        f"(line={e.lineno}, column={e.colno})"
                    ) from e

            # ---------------------------------------------------------
            # Timeout
            # ---------------------------------------------------------

            except asyncio.TimeoutError as e:

                # Stek bu yerda hech narsa demaydi -- u doim asyncio.wait_for
                # ichiga olib boradi. Qayta urinilgan timeout uchun o'nlab
                # qator traceback jurnalni ko'mib tashlaydi.
                self.logger.warning(
                    "Anthropic request timeout after %ds. attempt=%d/%d",
                    timeout_sec,
                    attempt,
                    self.max_retries,
                )

                if attempt == self.max_retries:

                    if progress:
                        await progress(
                            100,
                            "",
                            "AI javob berishga ulgurmadi",
                        )

                    raise TimeoutError("Anthropic request timeout") from e

            # ---------------------------------------------------------
            # API xatolari
            # ---------------------------------------------------------

            except anthropic.AuthenticationError:

                if progress:
                    await progress(
                        100,
                        "",
                        "AI kaliti noto'g'ri. Administratorga murojaat qiling.",
                    )

                raise

            except anthropic.BadRequestError:

                # Sxema yoki so'rov noto'g'ri: qayta urinish yordam bermaydi.
                self.logger.exception("Anthropic rejected the request")

                if progress:
                    await progress(
                        100,
                        "",
                        "AI so'rovni qabul qilmadi",
                    )

                raise

            except Exception as e:

                status_code = getattr(e, "status_code", None)

                self.logger.warning(
                    "Anthropic request failed. attempt=%d/%d status_code=%s",
                    attempt,
                    self.max_retries,
                    status_code,
                    exc_info=True,
                )

                if not self._is_retryable_error(e):

                    if progress:
                        await progress(
                            100,
                            "",
                            "AI so'rovida xatolik yuz berdi",
                        )

                    raise

                if attempt == self.max_retries:

                    if progress:
                        await progress(
                            100,
                            "",
                            "AI javob berishda xatolik yuz berdi. "
                            "Qayta urinib ko'ring.",
                        )

                    raise

            # ---------------------------------------------------------
            # Urinishlar orasidagi kutish
            # ---------------------------------------------------------

            if attempt < self.max_retries:
                sleep_seconds = 2 ** (attempt - 1)

                self.logger.info(
                    "Retrying Anthropic after %s seconds",
                    sleep_seconds,
                )

                await asyncio.sleep(sleep_seconds)

        raise RuntimeError("Anthropic request muvaffaqiyatsiz tugadi")

    # ------------------------------------------------------------------
    # AIProvider
    # ------------------------------------------------------------------

    async def parse_quiz_from_pdf(
            self,
            req: AIQuizParseRequest,
            progress: Optional[ProgressCb] = None,
    ) -> AIQuizParseResult:
        """PDF ni o'qib, savollarni sxema bo'yicha JSON qilib qaytaradi.

        Mistral'dan farqi: Claude OCR xizmati emas, shuning uchun PDF ichidagi
        rasmlarni alohida fayl qilib qaytara olmaydi -- ``image_map`` bo'sh
        qoladi va savollar rasmga Gemini'dagidek joy egallovchi nom bilan
        murojaat qiladi.
        """

        pdf_path = req.pdf_path

        if not os.path.exists(pdf_path):

            if progress:
                await progress(100, "", "Kechirasiz, PDF fayl topilmadi!")

            raise FileNotFoundError(f"Fayl topilmadi: {pdf_path}")

        pdf_size = os.path.getsize(pdf_path)

        if pdf_size > MAX_PDF_BYTES:

            if progress:
                await progress(
                    100,
                    "",
                    "PDF fayl juda katta. 32 MB dan kichik fayl yuboring.",
                )

            raise ValueError(
                f"PDF fayl juda katta: {pdf_size} bayt "
                f"(chegara {MAX_PDF_BYTES} bayt)"
            )

        if progress:
            await progress(15, "PDF AI serverga yuborilmoqda", "")

        def read_pdf() -> str:
            with open(pdf_path, "rb") as pdf_file:
                return base64.standard_b64encode(pdf_file.read()).decode("ascii")

        pdf_base64 = await asyncio.to_thread(read_pdf)

        self.logger.info(
            "PDF prepared for Anthropic. path=%s size=%d",
            pdf_path,
            pdf_size,
        )

        # Hujjat matndan oldin turishi kerak: model avval faylni ko'rib,
        # keyin topshiriqni o'qiydi.
        content = [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": pdf_base64,
                },
            },
            {
                "type": "text",
                "text": req.prompt,
            },
        ]

        return await self._parse_with_retries(
            content=content,
            req=req,
            timeout_sec=req.timeout_sec,
            progress=progress,
            start_percent=50,
            stage_message="AI PDF faylni tahlil qilmoqda",
        )

    async def generate_quiz_from_description(
            self,
            req: AIQuizParseRequest,
            progress: Optional[ProgressCb] = None,
            timeout_sec: int = 120,
    ) -> AIQuizParseResult:
        """Mavzu matni bo'yicha test yaratadi."""

        if progress:
            await progress(50, "So'rovingiz AIga jo'natilmoqda", "")

        content = [
            {
                "type": "text",
                "text": req.prompt,
            },
        ]

        return await self._parse_with_retries(
            content=content,
            req=req,
            timeout_sec=timeout_sec,
            progress=progress,
            start_percent=65,
            stage_message="AI savollar yaratmoqda",
        )
