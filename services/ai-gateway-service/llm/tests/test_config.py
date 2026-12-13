"""Every AI setting must come from the environment: no built-in defaults, no cap, no prices."""

import pytest

from llm import config


def test_all_variables_set_turns_the_ai_on():
    s = config.load()
    assert s.enabled
    assert s.models == {"card": "test-card-model", "escalation": "test-escalation-model",
                        "summary": "test-summary-model", "deep": "test-deep-model"}
    assert s.base_url == "http://fake"


@pytest.mark.parametrize("var", config.REQUIRED)
def test_each_missing_variable_turns_the_ai_off_and_is_named(monkeypatch, var):
    monkeypatch.delenv(var)
    s = config.load()
    assert not s.enabled
    assert var in s.off_message


def test_no_built_in_defaults_when_nothing_is_set(monkeypatch):
    for var in config.REQUIRED:
        monkeypatch.setenv(var, "")
    s = config.load()
    assert s.missing == list(config.REQUIRED)
    assert s.base_url == "" and s.api_key == ""
    assert set(s.models.values()) == {""}


def test_there_are_no_price_or_cap_settings():
    names = set(config.Settings.__dataclass_fields__)
    assert not {n for n in names if "price" in n or "cap" in n}


def test_optional_settings(monkeypatch):
    assert config.load().max_output_tokens is None and config.load().reasoning_effort is None
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "32000")
    monkeypatch.setenv("LLM_REASONING_EFFORT", "low")
    s = config.load()
    assert (s.max_output_tokens, s.reasoning_effort, s.enabled) == (32000, "low", True)
    monkeypatch.setenv("LLM_MAX_OUTPUT_TOKENS", "lots")
    assert "LLM_MAX_OUTPUT_TOKENS" in config.load().off_message
