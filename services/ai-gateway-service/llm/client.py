"""OpenAI-compatible chat completions client (implements types.LLMClient).

Works with any provider that speaks POST {base_url}/chat/completions. The API key is never put in an
exception or a log line.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from llm.config import Settings
from llm.types import ChatResult, LLMError, Usage

TIMEOUT_SECONDS = 120
RETRY_WAITS = (2, 8, 30)          # seconds before retry 1, 2, 3 (429, 5xx and network errors)
EXCERPT_CHARS = 200
FENCE = re.compile(r"^```[A-Za-z]*\s*\n?(.*?)\n?```$", re.DOTALL)


class OpenAICompatClient:
    """chat_json() for one OpenAI-compatible endpoint. `transport` and `sleep` exist for tests."""

    def __init__(self, settings: Settings, *, transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self._settings = settings
        self._http = httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport)
        self._sleep = sleep

    def chat_json(self, *, model: str, system: str, user: str, schema_name: str,
                  schema: dict[str, Any]) -> ChatResult:
        strict = {"type": "json_schema", "json_schema": {"name": schema_name, "schema": schema, "strict": True}}
        response = self._post(self._body(model, system, user, strict))
        if response.status_code == 400 and _rejects_schema(response.text):
            # Some providers have no strict JSON schema: ask for any JSON object and put the schema in the prompt.
            fallback_system = f"{system}\n\nReply with one JSON object matching this JSON Schema:\n{json.dumps(schema)}"
            body = self._body(model, fallback_system, user, {"type": "json_object"})
            response = self._post(body)
        if response.status_code != 200:
            raise LLMError(f"The AI provider answered {response.status_code}: {self._excerpt(response.text)}")
        data = self._json(response)
        if _finish_reason(data) == "length":
            raise LLMError("The model ran out of output tokens before finishing its answer (finish_reason=length). "
                           "Raise LLM_MAX_OUTPUT_TOKENS, or lower LLM_REASONING_EFFORT for a reasoning model.")
        return ChatResult(data=_content_object(data), usage=_usage(data), model=data.get("model") or model)

    def _post(self, body: dict[str, Any]) -> httpx.Response:
        """POST with retries on 429, 5xx and network errors. Returns the last response if retries run out."""
        url = f"{self._settings.base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {self._settings.api_key}"}
        for attempt in range(len(RETRY_WAITS) + 1):
            last = attempt == len(RETRY_WAITS)
            try:
                response = self._http.post(url, json=body, headers=headers)
            except httpx.TransportError as e:
                if last:
                    raise LLMError(f"Could not reach the AI provider ({type(e).__name__}).") from None
                self._sleep(RETRY_WAITS[attempt])
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if last:
                    return response
                self._sleep(_retry_after(response) or RETRY_WAITS[attempt])
                continue
            return response
        raise AssertionError("unreachable")  # the loop always returns or raises

    def _body(self, model: str, system: str, user: str, response_format: dict[str, Any]) -> dict[str, Any]:
        """Request body. Optional settings from .env are only sent when set."""
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
            "response_format": response_format,
        }
        if self._settings.max_output_tokens:
            body["max_completion_tokens"] = self._settings.max_output_tokens
        if self._settings.reasoning_effort:
            body["reasoning_effort"] = self._settings.reasoning_effort
        return body

    def _excerpt(self, text: str) -> str:
        """A short part of a provider error, with the API key blanked out."""
        key = self._settings.api_key
        if key:
            text = text.replace(key, "[key]")
        return text[:EXCERPT_CHARS]

    def _json(self, response: httpx.Response) -> dict[str, Any]:
        try:
            data = response.json()
        except ValueError:
            raise LLMError("The AI provider's answer was not JSON.") from None
        if not isinstance(data, dict):
            raise LLMError("The AI provider's answer was not a JSON object.")
        return data


def _finish_reason(data: dict[str, Any]) -> str | None:
    try:
        return data["choices"][0].get("finish_reason")
    except (KeyError, IndexError, TypeError, AttributeError):
        return None


def _rejects_schema(error_text: str) -> bool:
    """True when a 400 says the provider does not take this response_format or json_schema."""
    lowered = error_text.lower()
    return "response_format" in lowered or "json_schema" in lowered


def _retry_after(response: httpx.Response) -> float | None:
    """Seconds from a Retry-After header, when it is a number."""
    value = response.headers.get("retry-after")
    try:
        return float(value) if value is not None else None
    except ValueError:
        return None


def _content_object(data: dict[str, Any]) -> dict[str, Any]:
    """The JSON object in choices[0].message.content, without ``` fences."""
    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise LLMError("The AI provider's answer had no message content.") from None
    if not isinstance(content, str):
        raise LLMError("The AI answer was not text.")
    text = content.strip()
    fenced = FENCE.match(text)
    if fenced:
        text = fenced.group(1).strip()
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        raise LLMError("The AI answer was not valid JSON.") from None
    if not isinstance(parsed, dict):
        raise LLMError("The AI answer was not a JSON object.")
    return parsed


def _usage(data: dict[str, Any]) -> Usage:
    usage = data.get("usage") or {}
    details = usage.get("prompt_tokens_details") or {}
    return Usage(
        input_tokens=int(usage.get("prompt_tokens") or 0),
        cached_tokens=int(details.get("cached_tokens") or 0),
        output_tokens=int(usage.get("completion_tokens") or 0),
    )
