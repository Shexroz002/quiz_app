"""The solution model on Claude.

Same surface as the Gemini ``SolutionClient`` — ``solve`` and ``recognize``,
returning ``ModelReply`` and raising ``SolutionModelError`` — so the generator,
the validators and the blind check against the key work unchanged. Which one
runs is ``SOLUTION_PROVIDER``; the model is ``ANTHROPIC_MODEL``, the one quiz
generation on Claude uses.

The schemas in ``schema.py`` and ``concept.py`` are written for Gemini; they
are translated here, never edited, so switching back costs nothing.
"""

import base64
import json
import logging
import time
from typing import Any

import anthropic

from app.core.config import settings
from app.services.solution.client import ModelReply, SolutionClient, SolutionModelError
from app.services.solution.prompts import RECOGNIZE_PROMPT
from app.services.solution.schema import RECOGNIZE_SCHEMA, SOLUTION_SCHEMA

logger = logging.getLogger(__name__)

#: Room for the thinking plus a long solution; streamed, so no HTTP timeout.
MAX_TOKENS = 32000
#: Not worth starting a call with less time than this left in the budget.
_MIN_CALL_SEC = 8
#: Models that take the server-side refusal fallback (``fallbacks="default"``).
_FALLBACK_MODELS = frozenset({
    "claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5",
})
_FALLBACK_BETA = "server-side-fallback-2026-07-01"
#: Schemas whose structured-output grammar Claude refused to compile (the maths
#: solution is one: "The compiled grammar is too large"). For these the schema
#: goes into the prompt instead, and the validator checks the reply as before.
_TOO_BIG: set[str] = set()


def claude_schema(node: Any) -> Any:
    """A Gemini response schema as the JSON Schema Claude's structured output takes.

    Upper-case type names become lower-case; ``nullable`` becomes ``anyOf`` with
    null; ``propertyOrdering`` becomes the order of ``properties`` (the model
    writes fields in that order, so the steps still come before the answer);
    every object gets ``additionalProperties: false``.
    """
    if isinstance(node, list):
        return [claude_schema(item) for item in node]
    if not isinstance(node, dict):
        return node
    nullable = bool(node.get("nullable"))
    order = node.get("propertyOrdering") or []
    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in ("nullable", "propertyOrdering"):
            continue
        if key == "type" and isinstance(value, str):
            out[key] = value.lower()
        elif key == "properties" and isinstance(value, dict):
            names = [n for n in order if n in value] + [n for n in value if n not in order]
            out[key] = {name: claude_schema(value[name]) for name in names}
        else:
            out[key] = claude_schema(value)
    if out.get("type") == "object":
        out["additionalProperties"] = False
    return {"anyOf": [out, {"type": "null"}]} if nullable else out


class ClaudeSolutionClient:
    """Solves and explains on Claude, with the solution schemas as structured output."""

    def __init__(self, *, api_key: str | None = None, model: str | None = None):
        # The SDK already retries 429, 5xx and dropped connections twice.
        self._client = anthropic.Anthropic(api_key=api_key or settings.ANTHROPIC_API_KEY, max_retries=2)
        self.model = model or settings.ANTHROPIC_MODEL

    def solve(
        self,
        prompt: str,
        *,
        images: list[tuple[bytes, str]] = (),
        previous: str | None = None,
        repair: str | None = None,
        temperature: float = 0.2,
        deadline: float | None = None,
        schema: dict | None = None,
    ) -> ModelReply:
        """Solves or explains a problem; ``repair`` sends the broken reply back with what to fix.

        ``temperature`` is accepted for the shared interface and ignored: current
        Claude models reject sampling parameters, and two rounds already differ.
        """
        content: list[dict] = [_image(data, mime) for data, mime in images]
        content.append({"type": "text", "text": prompt})
        messages = [{"role": "user", "content": content}]
        if previous is not None and repair is not None:
            messages += [
                {"role": "assistant", "content": [{"type": "text", "text": previous}]},
                {"role": "user", "content": [{"type": "text", "text": repair}]},
            ]
        return self._call(messages, schema=schema or SOLUTION_SCHEMA, deadline=deadline)

    def recognize(self, image: bytes, mime_type: str) -> ModelReply:
        """Reads the problem off a photo, inside the HTTP call the app waits on."""
        messages = [{"role": "user", "content": [_image(image, mime_type), {"type": "text", "text": RECOGNIZE_PROMPT}]}]
        return self._call(
            messages,
            schema=RECOGNIZE_SCHEMA,
            deadline=time.monotonic() + settings.SOLUTION_RECOGNIZE_BUDGET_SEC,
            effort="low",
        )

    def _call(self, messages: list[dict], *, schema: dict, deadline: float | None,
              effort: str | None = None) -> ModelReply:
        translated = claude_schema(schema)
        key = json.dumps(translated, sort_keys=True)
        if key not in _TOO_BIG:
            try:
                return self._request(messages, translated, structured=True, deadline=deadline, effort=effort)
            except SolutionModelError as exc:
                if "grammar is too large" not in str(exc):
                    raise
                logger.info("Schema too large for structured output; asking for JSON in the prompt")
                _TOO_BIG.add(key)
        return self._request(messages, translated, structured=False, deadline=deadline, effort=effort)

    def _request(self, messages: list[dict], schema: dict, *, structured: bool, deadline: float | None,
                 effort: str | None) -> ModelReply:
        if not structured:
            messages = _with_schema_in_prompt(messages, schema)
        timeout = float(settings.ANTHROPIC_REQUEST_TIMEOUT_SEC)
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining < _MIN_CALL_SEC:
                raise SolutionModelError("time budget spent before the call")
            timeout = min(timeout, remaining)
        output_config: dict[str, Any] = {}
        if structured:
            output_config["format"] = {"type": "json_schema", "schema": schema}
        if effort or settings.ANTHROPIC_EFFORT:
            output_config["effort"] = effort or settings.ANTHROPIC_EFFORT
        kwargs: dict[str, Any] = {
            "model": self.model,
            "max_tokens": MAX_TOKENS,
            "messages": messages,
        }
        if output_config:
            kwargs["output_config"] = output_config
        if self.model in _FALLBACK_MODELS:
            # A false-positive refusal is answered by the next model instead of failing.
            kwargs["betas"] = [_FALLBACK_BETA]
            kwargs["fallbacks"] = "default"

        started = time.monotonic()
        try:
            with self._client.with_options(timeout=timeout).beta.messages.stream(**kwargs) as stream:
                message = stream.get_final_message()
        except anthropic.BadRequestError as exc:
            # The request itself is wrong for this model; no retry will fix it.
            logger.error("Solution model rejected the request (%s): %s", self.model, str(exc)[:300])
            raise SolutionModelError(f"400 {exc}") from exc
        except anthropic.RateLimitError as exc:
            raise SolutionModelError(f"429 busy: {exc}") from exc
        except anthropic.APIStatusError as exc:
            raise SolutionModelError(f"{exc.status_code} {exc}") from exc
        except (anthropic.APITimeoutError, anthropic.APIConnectionError) as exc:
            raise SolutionModelError(f"504 timeout or connection: {exc}") from exc

        latency = int((time.monotonic() - started) * 1000)
        if message.stop_reason == "refusal":
            category = getattr(getattr(message, "stop_details", None), "category", None)
            raise SolutionModelError(f"refused ({category})")
        if message.stop_reason == "max_tokens":
            raise SolutionModelError(f"reply cut at max_tokens={MAX_TOKENS}")
        text = _json_text(next((b.text for b in message.content if b.type == "text"), ""))
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise SolutionModelError(f"non-JSON reply ({len(text)} chars)") from exc
        if not isinstance(data, dict):
            raise SolutionModelError("top level is not an object")
        return ModelReply(data=data, raw=text, model=message.model, latency_ms=latency)


def _with_schema_in_prompt(messages: list[dict], schema: dict) -> list[dict]:
    """A copy of ``messages`` whose first user turn ends with the answer format."""
    note = (
        "\n\nANSWER FORMAT: reply with ONE JSON object and nothing else — no code fences, "
        "no text before or after it. It must match this JSON Schema, with the fields in "
        "the order listed:\n" + json.dumps(schema, ensure_ascii=False)
    )
    first = dict(messages[0])
    first["content"] = [*first["content"], {"type": "text", "text": note}]
    return [first, *messages[1:]]


def _json_text(text: str) -> str:
    """The JSON object in a reply, should the model wrap it in a fence or a sentence."""
    text = text.strip()
    start, end = text.find("{"), text.rfind("}")
    return text[start:end + 1] if start != -1 and end > start else text


def _image(data: bytes, mime_type: str) -> dict:
    return {
        "type": "image",
        "source": {"type": "base64", "media_type": mime_type, "data": base64.b64encode(data).decode()},
    }


def solution_client():
    """The solution model chosen by ``SOLUTION_PROVIDER``: Claude by default, Gemini on request."""
    if (settings.SOLUTION_PROVIDER or "anthropic").strip().lower() == "gemini":
        return SolutionClient()
    return ClaudeSolutionClient()
