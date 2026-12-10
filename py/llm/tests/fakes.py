"""Fakes for the AI logic tests: an LLMClient, a Repo and a Budget held in memory, plus sample data. Owned by Q2.

No database and no network. FakeClient calls `respond(call)` for each request, so a test decides each answer.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any, Callable

from llm.types import BudgetExceeded, CardInput, ChatResult, Usage

# ---- client ----------------------------------------------------------------------------------------------------


@dataclass
class Call:
    model: str
    system: str
    user: str
    schema_name: str
    schema: dict[str, Any]
    max_output_tokens: int


class FakeClient:
    """LLMClient fake. `respond(call)` returns the parsed JSON answer; every call is kept in `calls`."""

    def __init__(self, respond: Callable[[Call], dict[str, Any]]) -> None:
        self.respond = respond
        self.calls: list[Call] = []

    def chat_json(self, *, model: str, system: str, user: str, schema_name: str, schema: dict[str, Any],
                  max_output_tokens: int = 4000) -> ChatResult:
        call = Call(model, system, user, schema_name, schema, max_output_tokens)
        self.calls.append(call)
        return ChatResult(data=self.respond(call), usage=Usage(input_tokens=1000, cached_tokens=200, output_tokens=100),
                          model=model)


class FakeRepo:
    """Repo fake. `current` maps oracle_id -> stored oracle_text_hash for the card prompt version."""

    def __init__(self, cards: list[CardInput], current: dict[str, str] | None = None) -> None:
        self.cards = cards
        self.current: dict[str, str] = dict(current or {})
        self.saved_cards: list[tuple[dict[str, Any], str, str]] = []
        self.reviews: dict[tuple[str, str, str], dict[str, Any]] = {}
        self.saved_reviews: list[tuple[str, str, str, str, list[dict[str, str]]]] = []

    def load_cards(self, oracle_ids: list[str]) -> list[CardInput]:
        by_id = {c.oracle_id: c for c in self.cards}
        return [by_id[i] for i in oracle_ids if i in by_id]

    def current_card_results(self, oracle_ids: list[str], prompt_version: str) -> dict[str, str]:
        return {i: self.current[i] for i in oracle_ids if i in self.current}

    def save_card_result(self, result: dict[str, Any], oracle_text_hash: str, model: str) -> None:
        self.saved_cards.append((result, oracle_text_hash, model))
        self.current[result["oracle_id"]] = oracle_text_hash

    def get_review(self, decklist_hash: str, level: str, prompt_version: str) -> dict[str, Any] | None:
        return self.reviews.get((decklist_hash, level, prompt_version))

    def save_review(self, decklist_hash: str, level: str, prompt_version: str, model: str,
                    sections: list[dict[str, str]]) -> None:
        self.saved_reviews.append((decklist_hash, level, prompt_version, model, sections))


class FakeBudget:
    """Budget fake. Raises BudgetExceeded for the purposes in `exceed`. Records every check and usage."""

    def __init__(self, exceed: set[str] | None = None) -> None:
        self.exceed = set(exceed or ())
        self.checks: list[str] = []
        self.records: list[tuple[str, str, Usage, int | None]] = []

    def check(self, purpose: str) -> None:
        self.checks.append(purpose)
        if purpose in self.exceed:
            raise BudgetExceeded(purpose)

    def record(self, purpose: str, model: str, usage: Usage, job_id: int | None) -> float:
        self.records.append((purpose, model, usage, job_id))
        return 0.0


# ---- card answers ----------------------------------------------------------------------------------------------

def make_cards(n: int, *, baseline: list[dict[str, str]] | None = None) -> list[CardInput]:
    """n cards with ids card-000, card-001 ... Their text hash is a fixed string per card."""
    return [
        CardInput(
            oracle_id=f"card-{i:03d}",
            name=f"Card {i:03d}",
            type_line="Creature - Elf",
            oracle_text=f"Text of card {i:03d}.",
            oracle_text_hash=f"hash-{i:03d}",
            baseline=list(baseline or []),
        )
        for i in range(n)
    ]


def card_ids(user_json: str) -> list[str]:
    """The oracle_ids of a card batch, read from the user message the code sent."""
    return [c["oracle_id"] for c in json.loads(user_json)]


def plain_answer(oracle_id: str) -> dict[str, Any]:
    """A valid, high-confidence answer that changes nothing."""
    return {"oracle_id": oracle_id, "confirm": [], "remove": [], "add": [], "note": "A plain card.",
            "confidence": "high"}


def card_responder(overrides: dict[tuple[str, str], dict[str, Any] | None] | None = None,
                   ) -> Callable[[Call], dict[str, Any]]:
    """A respond() for the card pass. Each card gets plain_answer unless overrides[(model, oracle_id)] says otherwise.
    An override of None leaves that card out of the answer."""
    table = dict(overrides or {})

    def respond(call: Call) -> dict[str, Any]:
        answers = []
        for oracle_id in card_ids(call.user):
            key = (call.model, oracle_id)
            if key in table:
                if table[key] is not None:
                    answers.append(table[key])
            else:
                answers.append(plain_answer(oracle_id))
        return {"cards": answers}

    return respond


# ---- deck analysis ---------------------------------------------------------------------------------------------

def sample_analysis() -> dict[str, Any]:
    """A small DeckAnalysis dict with the fields the review message reads. Numbers are chosen to be unique."""
    cards = [
        {"oracle_id": "c-cmdr", "name": "Atraxa Sample", "board": "commander", "score": 100,
         "tags": [{"keyword": "lifegain", "role": "enabler", "source": "regex"}]},
        {"oracle_id": "c-a", "name": "Alpha Engine", "board": "main", "score": 80,
         "tags": [{"keyword": "lifegain_payoff", "role": "payoff", "source": "regex"}]},
        {"oracle_id": "c-b", "name": "Beta Draw", "board": "main", "score": 40,
         "tags": [{"keyword": "draw", "role": "enabler", "source": "regex"}]},
        {"oracle_id": "c-m", "name": "Maybe Card", "board": "maybe", "score": 95, "tags": []},
    ]
    return {
        "deck_version_id": 7,
        "rules_version": "rules-1",
        "data_version": "data-1",
        "computed_at": "2026-12-10T10:00:00+00:00",
        "keywords": [{"id": "lifegain", "name": "Lifegain", "abbr": "LG", "color": "#000000", "engine": True,
                      "definition": "Gains life."}],
        "cards": cards,
        "stats": {"total_cards": 100, "lands": 37, "nonlands": 63, "avg_mana_value": 3.21,
                  "curve": [{"mana_value": 2, "count": 9}],
                  "pips": {"W": 12, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
                  "color_identity": ["W"]},
        "edges": [],
        "keyword_map": {"keywords": [], "pairs": []},
        "themes": {
            "themes": [{"keyword": "lifegain", "card_count": 11, "strength": 64,
                        "core_ids": ["c-a"], "bridge_ids": ["c-cmdr"],
                        "gaps": [{"keyword": "lifegain_payoff", "have": 1, "need": 3}]}],
            "outside_count": 22,
        },
        "health": [{"id": "land_count", "label": "Lands", "status": "warn", "message": "Only 37 lands.",
                    "oracle_ids": []}],
        "bracket": {
            "estimate": 3, "estimate_name": "Upgraded", "target": 2, "over_by": 1,
            "cards_to_cut": ["c-b"],
            "rules": [{"id": "game_changers", "name": "Game Changers", "value": "2 cards", "status": "raises",
                       "floor": 3, "detail": "Two Game Changers.", "oracle_ids": ["c-b"]}],
            "combos": [], "unknowns": ["Mana base quality is not checked."], "source": "rules",
        },
        "power": {
            "score": 6.5, "raw_score": 6.4, "band": {"min": 4.0, "max": 8.0},
            "subscores": [{"id": "speed", "name": "Speed", "value": 7.0, "weight": 1.0,
                           "drivers": ["c-a"]}],
            "source": "rules",
        },
    }
