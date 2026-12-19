"""Anthropic provayderi: Mistral/Gemini bilan bir xil shartnoma bo'yicha."""

import asyncio
import base64
import json
import logging
from pathlib import Path
from tempfile import NamedTemporaryFile
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase

import anthropic
import httpx2 as httpx

from app.services.ai.base import AIQuizParseRequest
from app.services.ai.providers.anthropic_provider import AnthropicProvider, _as_json_schema

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "quiz_title": {"type": "STRING"},
        "subject": {"type": "STRING", "enum": ["Fizika", "Kimyo"]},
        "questions": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {"id": {"type": "INTEGER"}},
                "required": ["id"],
            },
        },
    },
    "required": ["quiz_title", "subject", "questions"],
}

ANSWER = {"quiz_title": "Kinematika", "subject": "Fizika", "questions": [{"id": 1}]}


def message(text, *, stop_reason="end_turn", category=None, model="claude-sonnet-5-5"):
    return SimpleNamespace(
        content=[
            SimpleNamespace(type="thinking", thinking=""),
            SimpleNamespace(type="text", text=text),
        ],
        stop_reason=stop_reason,
        stop_details=SimpleNamespace(category=category) if category else None,
        usage=SimpleNamespace(input_tokens=11, output_tokens=22),
        model=model,
    )


def api_error(status_code):
    request = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
    response = httpx.Response(status_code, request=request)
    return anthropic.APIStatusError("xato", response=response, body=None)


class _Stream:
    def __init__(self, outcome):
        self.outcome = outcome

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return False

    async def get_final_message(self):
        if isinstance(self.outcome, BaseException):
            raise self.outcome
        return self.outcome


class _Messages:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def stream(self, **kwargs):
        self.calls.append(kwargs)
        return _Stream(self.outcomes.pop(0) if self.outcomes else self.outcomes)


def provider(*outcomes, **options):
    instance = AnthropicProvider(
        api_key="test-key",
        model="claude-sonnet-5-5",
        logger=logging.getLogger("test"),
        **options,
    )
    instance.client = SimpleNamespace(messages=_Messages(outcomes))
    return instance


def request(prompt="Testni chiqar", pdf_path="", schema=SCHEMA):
    return AIQuizParseRequest(pdf_path=pdf_path, prompt=prompt, schema=schema, timeout_sec=30)


class SchemaNormalisationTests(TestCase):
    """Gemini sxemasi katta harfli, Claude esa standart JSON Schema kutadi."""

    def setUp(self):
        self.normalised = _as_json_schema(SCHEMA)

    def test_type_names_become_standard_json_schema(self):
        self.assertEqual(self.normalised["type"], "object")
        self.assertEqual(self.normalised["properties"]["quiz_title"]["type"], "string")
        self.assertEqual(self.normalised["properties"]["questions"]["type"], "array")
        self.assertEqual(
            self.normalised["properties"]["questions"]["items"]["properties"]["id"]["type"],
            "integer",
        )

    def test_every_object_forbids_extra_fields(self):
        self.assertFalse(self.normalised["additionalProperties"])
        self.assertFalse(
            self.normalised["properties"]["questions"]["items"]["additionalProperties"]
        )

    def test_enum_values_and_required_lists_are_untouched(self):
        self.assertEqual(
            self.normalised["properties"]["subject"]["enum"], ["Fizika", "Kimyo"]
        )
        self.assertEqual(
            self.normalised["required"], ["quiz_title", "subject", "questions"]
        )

    def test_the_shared_schema_is_not_modified_in_place(self):
        self.assertEqual(SCHEMA["type"], "OBJECT")
        self.assertNotIn("additionalProperties", SCHEMA)


class DescriptionTests(IsolatedAsyncioTestCase):
    async def test_the_prompt_goes_up_as_one_text_block(self):
        instance = provider(message(json.dumps(ANSWER)))

        result = await instance.generate_quiz_from_description(request("Kinematika"))

        call = instance.client.messages.calls[0]
        self.assertEqual(call["messages"][0]["content"], [
            {"type": "text", "text": "Kinematika"},
        ])
        self.assertEqual(result.data, ANSWER)
        self.assertEqual(result.provider, "anthropic")
        self.assertEqual(result.model, "claude-sonnet-5-5")

    async def test_the_answer_is_constrained_to_the_schema(self):
        instance = provider(message(json.dumps(ANSWER)))

        await instance.generate_quiz_from_description(request())

        output_config = instance.client.messages.calls[0]["output_config"]
        self.assertEqual(output_config["format"]["type"], "json_schema")
        self.assertEqual(output_config["format"]["schema"]["type"], "object")
        self.assertEqual(output_config["effort"], "medium")

    async def test_effort_can_be_turned_off(self):
        instance = provider(message(json.dumps(ANSWER)), effort=None)

        await instance.generate_quiz_from_description(request())

        self.assertNotIn("effort", instance.client.messages.calls[0]["output_config"])

    async def test_progress_is_reported_like_the_other_providers(self):
        steps = []

        async def progress(percent, text, error=None):
            steps.append(percent)

        instance = provider(message(json.dumps(ANSWER)))

        await instance.generate_quiz_from_description(request(), progress=progress)

        self.assertEqual(steps, [50, 65, 80])


class PdfTests(IsolatedAsyncioTestCase):
    def pdf(self, payload=b"%PDF-1.4 sinov"):
        handle = NamedTemporaryFile(suffix=".pdf", delete=False)
        handle.write(payload)
        handle.close()
        self.addCleanup(Path(handle.name).unlink, missing_ok=True)
        return handle.name

    async def test_the_document_is_sent_before_the_prompt(self):
        path = self.pdf()
        instance = provider(message(json.dumps(ANSWER)))

        result = await instance.parse_quiz_from_pdf(request(pdf_path=path))

        content = instance.client.messages.calls[0]["messages"][0]["content"]
        self.assertEqual(content[0]["type"], "document")
        self.assertEqual(content[0]["source"]["media_type"], "application/pdf")
        self.assertEqual(
            base64.standard_b64decode(content[0]["source"]["data"]), b"%PDF-1.4 sinov"
        )
        self.assertEqual(content[1]["type"], "text")
        # Claude OCR emas: rasmlar alohida fayl bo'lib qaytmaydi.
        self.assertIsNone(result.image_map)

    async def test_a_missing_file_never_reaches_the_api(self):
        instance = provider(message(json.dumps(ANSWER)))

        with self.assertRaises(FileNotFoundError):
            await instance.parse_quiz_from_pdf(request(pdf_path="/yoq/fayl.pdf"))

        self.assertEqual(instance.client.messages.calls, [])

    async def test_a_file_over_the_request_limit_is_refused_early(self):
        from app.services.ai.providers import anthropic_provider

        path = self.pdf(b"x" * 64)
        instance = provider(message(json.dumps(ANSWER)))
        original = anthropic_provider.MAX_PDF_BYTES
        anthropic_provider.MAX_PDF_BYTES = 32
        self.addCleanup(setattr, anthropic_provider, "MAX_PDF_BYTES", original)

        with self.assertRaises(ValueError) as caught:
            await instance.parse_quiz_from_pdf(request(pdf_path=path))

        self.assertIn("juda katta", str(caught.exception))
        self.assertEqual(instance.client.messages.calls, [])


class FailureTests(IsolatedAsyncioTestCase):
    async def test_broken_json_is_retried_and_then_succeeds(self):
        instance = provider(
            message("{yarim javob"),
            message(json.dumps(ANSWER)),
        )

        result = await instance.generate_quiz_from_description(request())

        self.assertEqual(len(instance.client.messages.calls), 2)
        self.assertEqual(result.data, ANSWER)

    async def test_broken_json_every_time_reports_it(self):
        instance = provider(*[message("{yarim")] * 3)

        with self.assertRaises(ValueError) as caught:
            await instance.generate_quiz_from_description(request())

        self.assertIn("JSON parsing error", str(caught.exception))
        self.assertEqual(len(instance.client.messages.calls), 3)

    async def test_an_empty_answer_counts_as_a_failure(self):
        instance = provider(*[message("   ")] * 3)

        with self.assertRaises(Exception):
            await instance.generate_quiz_from_description(request())

    async def test_a_refusal_is_reported_without_retrying(self):
        instance = provider(message("", stop_reason="refusal", category="cyber"))

        with self.assertRaises(ValueError) as caught:
            await instance.generate_quiz_from_description(request())

        self.assertIn("bosh tortdi", str(caught.exception))

    async def test_a_truncated_answer_asks_to_split_the_file(self):
        """Savol sonini foydalanuvchi tanlamaydi -- u faqat faylni bo'la oladi."""
        instance = provider(message(json.dumps(ANSWER)[:20], stop_reason="max_tokens"))

        with self.assertRaises(ValueError) as caught:
            await instance.generate_quiz_from_description(request())

        self.assertIn("qismlarga bo'lib", str(caught.exception))

    async def test_a_server_error_is_retried(self):
        instance = provider(api_error(503), message(json.dumps(ANSWER)))

        result = await instance.generate_quiz_from_description(request())

        self.assertEqual(len(instance.client.messages.calls), 2)
        self.assertEqual(result.data, ANSWER)

    async def test_a_bad_request_is_not_retried(self):
        request_object = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        instance = provider(anthropic.BadRequestError(
            "sxema noto'g'ri",
            response=httpx.Response(400, request=request_object),
            body=None,
        ))

        with self.assertRaises(anthropic.BadRequestError):
            await instance.generate_quiz_from_description(request())

        self.assertEqual(len(instance.client.messages.calls), 1)

    async def test_a_bad_api_key_is_not_retried(self):
        request_object = httpx.Request("POST", "https://api.anthropic.com/v1/messages")
        instance = provider(anthropic.AuthenticationError(
            "kalit noto'g'ri",
            response=httpx.Response(401, request=request_object),
            body=None,
        ))

        with self.assertRaises(anthropic.AuthenticationError):
            await instance.generate_quiz_from_description(request())

        self.assertEqual(len(instance.client.messages.calls), 1)

    async def test_a_timeout_is_retried_then_reported(self):
        instance = provider(*[asyncio.TimeoutError()] * 3)

        with self.assertRaises(TimeoutError):
            await instance.generate_quiz_from_description(request())

        self.assertEqual(len(instance.client.messages.calls), 3)


class FactoryTests(TestCase):
    def test_the_factory_knows_the_new_provider(self):
        from unittest.mock import patch

        from app.services.ai.providers.provider_factory import get_provider

        with patch("app.services.ai.providers.provider_factory.settings") as settings:
            settings.ANTHROPIC_API_KEY = "test-key"
            settings.ANTHROPIC_MODEL = "claude-sonnet-5-5"
            settings.ANTHROPIC_REQUEST_TIMEOUT_SEC = 120
            settings.ANTHROPIC_EFFORT = "medium"
            settings.ANTHROPIC_MAX_OUTPUT_TOKENS = 32000
            instance = get_provider("anthropic", logging.getLogger("test"))

        self.assertEqual(instance.name, "anthropic")
        self.assertEqual(instance.model, "claude-sonnet-5-5")


class PdfRoutingTests(TestCase):
    """PDF yo'li qaysi provayderga ketishi va promt unga mos kelishi."""

    def parsers(self):
        from app.services.pdf.tasks import quiz_tasks

        return next(
            value for value in vars(quiz_tasks).values()
            if hasattr(value, "PDF_PARSERS")
        )

    def test_pdf_quizzes_go_to_anthropic_by_default(self):
        self.assertEqual(self.parsers().DEFAULT_PDF_PROVIDER, "anthropic")

    def test_every_provider_gets_a_prompt_written_for_it(self):
        from app.services.ai.promt import QUIZ_PROMPT, QUIZ_PROMPT_MISTRAL

        table = self.parsers().PDF_PARSERS

        # Mistral promti OCR id'lariga tayanadi -- faqat Mistral'da ishlaydi.
        self.assertIs(table["mistral"][0], QUIZ_PROMPT_MISTRAL)
        self.assertIs(table["anthropic"][0], QUIZ_PROMPT)
        self.assertIs(table["gemini"][0], QUIZ_PROMPT)

    def test_an_unknown_provider_falls_back_instead_of_crashing(self):
        from unittest.mock import patch

        parsers = self.parsers()
        instance = parsers.__new__(parsers)
        instance.logger = logging.getLogger("test")

        with patch(
            "app.services.pdf.tasks.quiz_tasks.get_provider"
        ) as get_provider:
            instance._build_parser("deepseek")

        self.assertEqual(get_provider.call_args.args[0], "anthropic")


class PlaceholderImageTests(IsolatedAsyncioTestCase):
    """Rasm qaytarmaydigan provayderda joy egallovchi saqlanib qolmasligi kerak."""

    async def _save(self, images, image_map=None):
        from unittest.mock import AsyncMock, patch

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
                "question": "Savol?",
                "subject": "Fizika",
                "images": images,
                "options": [],
                "meta": {},
            }],
        }
        with patch.object(quiz_service, "PDFService") as pdf_service:
            pdf_service.return_value.save_image_map.return_value = image_map or {}
            from app.models.quiz.quiz import QuizGenerateType

            await quiz_service.save_quiz_from_json(
                db=db, data=data, user_id=1,
                pdf_path="/tmp/sinov.pdf" if image_map else None,
                quiz_generate_type=QuizGenerateType.PDF,
                image_map=image_map,
            )
        return [row for row in added if type(row).__name__ == "QuestionImage"]

    async def test_a_placeholder_without_a_file_is_dropped(self):
        saved = await self._save(["[image_1]", "img-2.png"])

        self.assertEqual(saved, [])

    async def test_a_real_url_from_the_model_is_kept(self):
        saved = await self._save(["https://example.com/rasm.png"])

        self.assertEqual([row.image_url for row in saved],
                         ["https://example.com/rasm.png"])

    async def test_a_mapped_file_is_kept(self):
        saved = await self._save(
            ["img-1.jpeg"], image_map={"img-1": "media/quiz/images/t/img-1.jpeg"}
        )

        self.assertEqual([row.image_url for row in saved],
                         ["media/quiz/images/t/img-1.jpeg"])
