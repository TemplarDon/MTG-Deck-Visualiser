"""Prompt and schema tests. Owned by Q2. No network, no database."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import yaml

from llm.config import rules_dir
from llm.keywords import load_keywords
from llm.prompts import (
    card_schema,
    card_system_prompt,
    card_user_message,
    review_schema,
    review_system_prompt,
    review_user_message,
)
from llm.tests.fakes import make_cards, sample_analysis


def _rule_ids() -> list[str]:
    data = yaml.safe_load((Path(rules_dir()) / "keywords.yaml").read_text(encoding="utf-8"))
    return [k["id"] for k in data["keywords"]]


def _strict_violations(node: Any, path: str = "$") -> list[str]:
    """Every object schema must set additionalProperties false and require every property."""
    problems: list[str] = []
    if isinstance(node, dict):
        if node.get("type") == "object":
            if node.get("additionalProperties") is not False:
                problems.append(f"{path}: additionalProperties is not false")
            if sorted(node.get("required", [])) != sorted(node.get("properties", {})):
                problems.append(f"{path}: required does not list every property")
        for key, value in node.items():
            problems += _strict_violations(value, f"{path}.{key}")
    elif isinstance(node, list):
        for i, value in enumerate(node):
            problems += _strict_violations(value, f"{path}[{i}]")
    return problems


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"-?\d+(?:\.\d+)?", text))


def test_card_system_prompt_lists_every_keyword_id():
    keywords = load_keywords(rules_dir())
    prompt = card_system_prompt(keywords)
    lines = prompt.splitlines()
    for keyword_id in _rule_ids():
        assert any(line.startswith(f"{keyword_id}: ") for line in lines), keyword_id


def test_card_system_prompt_is_identical_across_calls():
    keywords = load_keywords(rules_dir())
    assert card_system_prompt(keywords) == card_system_prompt(load_keywords(rules_dir()))


def test_card_schema_enum_equals_keyword_ids():
    ids = _rule_ids()
    schema = card_schema(ids)
    card = schema["properties"]["cards"]["items"]
    assert card["properties"]["confirm"]["items"]["enum"] == ids
    assert card["properties"]["remove"]["items"]["enum"] == ids
    assert card["properties"]["add"]["items"]["properties"]["keyword"]["enum"] == ids
    assert card["properties"]["add"]["items"]["properties"]["role"]["enum"] == ["enabler", "payoff"]


def test_card_schema_is_strict_at_every_object_level():
    assert _strict_violations(card_schema(_rule_ids())) == []


def test_review_schema_is_strict_and_lists_the_headings():
    for level, count in (("summary", 4), ("deep", 6)):
        schema = review_schema(level)
        assert _strict_violations(schema) == [], level
        heading = schema["properties"]["sections"]["items"]["properties"]["heading"]
        assert len(heading["enum"]) == count


def test_card_user_message_is_compact_json_of_the_card_fields_only():
    cards = make_cards(2)
    data = json.loads(card_user_message(cards))
    assert [c["oracle_id"] for c in data] == ["card-000", "card-001"]
    assert set(data[0]) == {"oracle_id", "name", "type_line", "oracle_text", "baseline"}
    assert "oracle_text_hash" not in card_user_message(cards)


def test_review_system_prompt_gives_the_headings_in_order():
    prompt = review_system_prompt("deep")
    positions = [prompt.index(h) for h in (
        "Game plan", "How the themes fit", "Key engines and combos", "Three weak spots",
        "Cuts and adds toward your target bracket", "Mulligan and early turns",
    )]
    assert positions == sorted(positions)


def test_review_user_message_uses_only_the_analysis_values():
    analysis = sample_analysis()
    message = review_user_message("Test Deck", analysis)
    assert "6.5" in message                       # power score
    assert '"estimate":3' in message              # bracket estimate
    allowed = _numbers(json.dumps(analysis, ensure_ascii=False))
    assert _numbers(message) <= allowed           # no number that is not in the analysis input


def test_review_user_message_names_cards_and_leaves_out_maybe_board():
    message = review_user_message("Test Deck", sample_analysis())
    assert "Alpha Engine" in message
    assert "Maybe Card" not in message           # maybe-board cards are not in the top cards
    assert "c-a" not in message                  # ids are replaced by card names
