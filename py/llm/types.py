"""Shared interfaces for the llm service. Owned by step 0; agents use them, never edit them.

Two agents build this service in parallel:
  - Q1 (infrastructure): client.py implements LLMClient, store.py implements Repo, budget.py implements Budget,
    worker.py, app.py.
  - Q2 (AI logic): card_pass.py and review.py, which only talk to the world through these Protocols, so they can
    be tested with fakes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol

PURPOSES = ("card", "escalation", "summary", "deep")


@dataclass
class Usage:
    input_tokens: int = 0
    cached_tokens: int = 0       # part of input_tokens served from the provider's prompt cache
    output_tokens: int = 0


@dataclass
class ChatResult:
    data: dict[str, Any]         # the parsed JSON object the model returned
    usage: Usage
    model: str                   # model id the provider reports (falls back to the requested id)


class LLMError(Exception):
    """The provider call failed for good (after retries), or the answer was not valid JSON."""


class BudgetExceeded(Exception):
    """The monthly cap (or the expensive-task share of it) is reached; the job ends as over_budget."""


class LLMClient(Protocol):
    def chat_json(self, *, model: str, system: str, user: str, schema_name: str,
                  schema: dict[str, Any], max_output_tokens: int = 4000) -> ChatResult:
        """One chat completion that must return a JSON object matching `schema` (a JSON Schema dict).
        Raises LLMError."""
        ...


@dataclass
class CardInput:
    """What the card pass sends about one card. Nothing else (no images, prices, rulings)."""
    oracle_id: str
    name: str
    type_line: str
    oracle_text: str
    oracle_text_hash: str        # lower-case hex sha256 of oracle_text ('' text -> hash of '')
    baseline: list[dict[str, str]] = field(default_factory=list)   # [{"keyword", "role", "source"}]


class Repo(Protocol):
    """Database access the AI logic needs."""

    def load_cards(self, oracle_ids: list[str]) -> list[CardInput]:
        """Card data from card.cards plus baseline tags from analysis.card_mechanics (read-only grant).
        Keeps the input order; unknown ids are left out."""
        ...

    def current_card_results(self, oracle_ids: list[str], prompt_version: str) -> dict[str, str]:
        """oracle_id -> oracle_text_hash of the stored result for this prompt version."""
        ...

    def save_card_result(self, result: dict[str, Any], oracle_text_hash: str, model: str) -> None:
        """Upsert one CardAITags dict (contracts/common.yaml) into llm.card_llm_tags."""
        ...

    def get_review(self, decklist_hash: str, level: str, prompt_version: str) -> dict[str, Any] | None: ...

    def save_review(self, decklist_hash: str, level: str, prompt_version: str, model: str,
                    sections: list[dict[str, str]]) -> None: ...


class Budget(Protocol):
    def check(self, purpose: str) -> None:
        """Raise BudgetExceeded if a call for this purpose must not be made now."""
        ...

    def record(self, purpose: str, model: str, usage: Usage, job_id: int | None) -> float:
        """Store the call in llm.usage and return its cost in USD."""
        ...
