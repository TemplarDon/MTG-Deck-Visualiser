"""OpenAI-compatible client, with httpx.MockTransport. No network calls."""

from __future__ import annotations

import dataclasses

import json

import httpx
import pytest

from llm.client import OpenAICompatClient
from llm.types import LLMError

SCHEMA = {"type": "object", "properties": {"ok": {"type": "boolean"}}, "required": ["ok"],
          "additionalProperties": False}
SYSTEM = "You are a test."
USER = "Say yes."


def answer(content: str, *, prompt_tokens: int = 10, completion_tokens: int = 5, cached: int | None = None,
           model: str = "gpt-6-luna") -> httpx.Response:
    usage: dict = {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}
    if cached is not None:
        usage["prompt_tokens_details"] = {"cached_tokens": cached}
    body = {"model": model, "choices": [{"message": {"role": "assistant", "content": content}}], "usage": usage}
    return httpx.Response(200, json=body)


def make_client(settings, handler, sleeps: list[float] | None = None) -> OpenAICompatClient:
    recorded = sleeps if sleeps is not None else []
    return OpenAICompatClient(settings, transport=httpx.MockTransport(handler), sleep=recorded.append)


def call(client: OpenAICompatClient, **overrides):
    args = {"model": "gpt-6-luna", "system": SYSTEM, "user": USER, "schema_name": "yes_no",
            "schema": SCHEMA}
    args.update(overrides)
    return client.chat_json(**args)


def test_strict_schema_request_body_is_exact(settings):
    seen = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["body"] = json.loads(request.content)
        seen["auth"] = request.headers["authorization"]
        seen["url"] = str(request.url)
        return answer('{"ok": true}')

    result = call(make_client(settings, handler))

    assert seen["url"] == "http://fake/chat/completions"
    assert seen["auth"] == "Bearer test-key"
    assert seen["body"] == {
        "model": "gpt-6-luna",
        "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": USER}],
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": "yes_no", "schema": SCHEMA, "strict": True}},
    }
    assert result.data == {"ok": True}


def test_429_then_200_retries_and_succeeds(settings):
    responses = [httpx.Response(429, text="slow down"), answer('{"ok": false}')]
    sleeps: list[float] = []

    result = call(make_client(settings, lambda request: responses.pop(0), sleeps))

    assert result.data == {"ok": False}
    assert sleeps == [2]


def test_retry_after_header_is_honoured(settings):
    responses = [httpx.Response(503, headers={"Retry-After": "7"}), answer('{"ok": true}')]
    sleeps: list[float] = []

    call(make_client(settings, lambda request: responses.pop(0), sleeps))

    assert sleeps == [7.0]


def test_retries_run_out_and_raise_llmerror(settings):
    sleeps: list[float] = []
    attempts = []

    def handler(request):
        attempts.append(1)
        return httpx.Response(500, text="provider broke")

    with pytest.raises(LLMError, match="500"):
        call(make_client(settings, handler, sleeps))
    assert len(attempts) == 4
    assert sleeps == [2, 8, 30]


def test_400_about_response_format_falls_back_to_json_object(settings):
    bodies = []

    def handler(request):
        body = json.loads(request.content)
        bodies.append(body)
        if body["response_format"]["type"] == "json_schema":
            return httpx.Response(400, json={"error": {"message": "Unsupported value: response_format"}})
        return answer('{"ok": true}')

    result = call(make_client(settings, handler))

    assert result.data == {"ok": True}
    assert len(bodies) == 2
    assert bodies[1]["response_format"] == {"type": "json_object"}
    system = bodies[1]["messages"][0]["content"]
    assert system.startswith(SYSTEM)
    assert "Reply with one JSON object matching this JSON Schema:\n" + json.dumps(SCHEMA) in system


def test_400_for_another_reason_is_not_retried(settings):
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(400, text="max_completion_tokens is too large")

    with pytest.raises(LLMError, match="400"):
        call(make_client(settings, handler))
    assert len(calls) == 1


def test_fenced_json_is_parsed(settings):
    fenced = "```json\n{\"ok\": true}\n```"

    result = call(make_client(settings, lambda request: answer(fenced)))

    assert result.data == {"ok": True}


def test_invalid_json_raises_llmerror(settings):
    with pytest.raises(LLMError, match="not valid JSON"):
        call(make_client(settings, lambda request: answer("Sure! Here you go.")))


def test_json_that_is_not_an_object_raises_llmerror(settings):
    with pytest.raises(LLMError, match="not a JSON object"):
        call(make_client(settings, lambda request: answer("[1, 2, 3]")))


def test_usage_and_reported_model_are_returned(settings):
    handler = lambda request: answer('{"ok": true}', prompt_tokens=1000, completion_tokens=40, cached=600,
                                     model="gpt-6-luna-2026")

    result = call(make_client(settings, handler))

    assert result.usage.input_tokens == 1000
    assert result.usage.cached_tokens == 600
    assert result.usage.output_tokens == 40
    assert result.model == "gpt-6-luna-2026"


def test_missing_cached_tokens_count_as_zero(settings):
    body = {"model": "m", "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 1, "prompt_tokens_details": None}}

    result = call(make_client(settings, lambda request: httpx.Response(200, json=body)))

    assert result.usage.cached_tokens == 0


def test_api_key_is_not_in_error_text(settings):
    def handler(request):
        return httpx.Response(401, text=f"Incorrect API key provided: {settings.api_key}")

    with pytest.raises(LLMError) as info:
        call(make_client(settings, handler))
    assert "test-key" not in str(info.value)
    assert "[key]" in str(info.value)


def test_network_error_is_retried_then_raised_without_the_key(settings):
    sleeps: list[float] = []

    def handler(request):
        raise httpx.ConnectError(f"refused for key test-key")

    with pytest.raises(LLMError) as info:
        call(make_client(settings, handler, sleeps))
    assert sleeps == [2, 8, 30]
    assert "test-key" not in str(info.value)


def test_optional_settings_are_sent_only_when_set(settings):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return answer('{"ok": true}')

    call(make_client(settings, handler))
    tuned = dataclasses.replace(settings, max_output_tokens=32000, reasoning_effort="low")
    call(make_client(tuned, handler))

    assert "max_completion_tokens" not in seen[0] and "reasoning_effort" not in seen[0]
    assert seen[1]["max_completion_tokens"] == 32000
    assert seen[1]["reasoning_effort"] == "low"


def test_a_truncated_answer_says_which_setting_to_change(settings):
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"choices": [{"message": {"content": ""}, "finish_reason": "length"}],
                                         "usage": {"prompt_tokens": 10, "completion_tokens": 4000}})

    with pytest.raises(LLMError, match="LLM_MAX_OUTPUT_TOKENS"):
        call(make_client(settings, handler))
