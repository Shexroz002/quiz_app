import json
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from app.services.solution import claude_client
from app.services.solution.claude_client import (
    ClaudeSolutionClient,
    _json_text,
    _with_schema_in_prompt,
    claude_schema,
    solution_client,
)
from app.services.solution.client import ModelReply, SolutionClient, SolutionModelError
from app.services.solution.concept import CONCEPT_SCHEMA
from app.services.solution.schema import SOLUTION_SCHEMA


class SchemaTranslationTests(TestCase):
    def test_no_gemini_keys_survive_and_every_object_is_closed(self):
        text = json.dumps(claude_schema(SOLUTION_SCHEMA))
        for word in ("nullable", "propertyOrdering", '"OBJECT"', '"STRING"'):
            self.assertNotIn(word, text)

        def objects(node):
            if isinstance(node, dict):
                if node.get("type") == "object":
                    yield node
                for value in node.values():
                    yield from objects(value)
            elif isinstance(node, list):
                for value in node:
                    yield from objects(value)

        self.assertTrue(all(o.get("additionalProperties") is False for o in objects(claude_schema(CONCEPT_SCHEMA))))

    def test_a_nullable_field_may_be_null(self):
        note = claude_schema(SOLUTION_SCHEMA)["properties"]["problem_note"]
        self.assertEqual(note, {"anyOf": [{"type": "string"}, {"type": "null"}]})

    def test_the_answer_still_comes_after_the_reasoning(self):
        names = list(claude_schema(CONCEPT_SCHEMA)["properties"])
        self.assertLess(names.index("steps"), names.index("chosen_option"))
        self.assertLess(names.index("chosen_option"), names.index("hints"))


class PromptModeTests(TestCase):
    def test_the_schema_is_added_to_the_first_turn_only(self):
        messages = [{"role": "user", "content": [{"type": "text", "text": "Q"}]},
                    {"role": "assistant", "content": [{"type": "text", "text": "{}"}]},
                    {"role": "user", "content": [{"type": "text", "text": "fix"}]}]
        out = _with_schema_in_prompt(messages, {"type": "object"})
        self.assertIn("ANSWER FORMAT", out[0]["content"][-1]["text"])
        self.assertEqual(messages[0]["content"], [{"type": "text", "text": "Q"}], "the original is untouched")
        self.assertEqual(out[1:], messages[1:])

    def test_a_fenced_reply_is_unwrapped(self):
        self.assertEqual(_json_text('```json\n{"a": 1}\n```'), '{"a": 1}')
        self.assertEqual(_json_text('Mana: {"a": {"b": 2}} tayyor'), '{"a": {"b": 2}}')


class FallbackTests(TestCase):
    def setUp(self):
        claude_client._TOO_BIG.clear()
        self.addCleanup(claude_client._TOO_BIG.clear)

    def test_a_schema_too_big_to_compile_goes_into_the_prompt_and_is_remembered(self):
        client = ClaudeSolutionClient.__new__(ClaudeSolutionClient)
        calls = []

        def request(messages, schema, *, structured, deadline, effort):
            calls.append(structured)
            if structured:
                raise SolutionModelError("400 The compiled grammar is too large")
            return ModelReply(data={"ok": True}, raw="{}", model="m", latency_ms=1)

        with patch.object(client, "_request", side_effect=request):
            client._call([{"role": "user", "content": []}], schema=SOLUTION_SCHEMA, deadline=None)
            client._call([{"role": "user", "content": []}], schema=SOLUTION_SCHEMA, deadline=None)
        self.assertEqual(calls, [True, False, False])

    def test_other_errors_are_not_swallowed(self):
        client = ClaudeSolutionClient.__new__(ClaudeSolutionClient)
        with patch.object(client, "_request", side_effect=SolutionModelError("529 overloaded")):
            with self.assertRaises(SolutionModelError):
                client._call([{"role": "user", "content": []}], schema=CONCEPT_SCHEMA, deadline=None)


class ProviderTests(TestCase):
    def test_claude_by_default_gemini_on_request(self):
        with patch.object(claude_client.settings, "SOLUTION_PROVIDER", "anthropic"):
            self.assertIsInstance(solution_client(), ClaudeSolutionClient)
        with patch.object(claude_client.settings, "SOLUTION_PROVIDER", "gemini"), \
                patch.object(claude_client, "SolutionClient", return_value=SimpleNamespace(kind="gemini")):
            self.assertEqual(solution_client().kind, "gemini")
