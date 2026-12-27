"""The limits for one chat message, from the chat section of config/rules/llm.yaml."""

from __future__ import annotations

from dataclasses import dataclass, fields

import yaml

from llm import config


@dataclass(frozen=True)
class Limits:
    ai_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int
    tool_seconds: float
    message_seconds: float
    result_characters: int
    daily_messages: int
    monthly_messages: int
    recent_turns: int
    compact_at_turns: int


def load() -> Limits:
    chat = yaml.safe_load((config.rules_dir() / "llm.yaml").read_text(encoding="utf-8"))["chat"]
    return Limits(**{f.name: chat[f.name] for f in fields(Limits)})
