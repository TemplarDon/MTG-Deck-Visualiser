"""Shared by the tools: names to cards, and what an unfinished deck changes."""

from __future__ import annotations

from llm.agent.gate import Run, ToolError
from mtg_common.analysis_models import HealthCheck

DECK_SIZE = 100
CLOSE_NAMES_FOR = 5       # looking for close names is slow, so only for the first few wrong ones


def resolve(run: Run, names: list[str]) -> tuple[list[str], list[dict]]:
    """(ids in the order given, repeats kept; what was not found, with close names)."""
    ids, missing = [], []
    for name in names:
        if found := run.index.find(name):
            ids.append(found)
        else:
            missing.append({"name": name, "did_you_mean": run.index.close(name) if len(missing) < CLOSE_NAMES_FOR else []})
    return ids, missing


def resolve_all(run: Run, names: list[str]) -> list[str]:
    ids, missing = resolve(run, names)
    if missing:
        raise ToolError("not_found", "No card has this name.", not_found=missing)
    return ids


def one_of(value: str, options: list[str], what: str) -> str:
    """The option with this name, in any case."""
    for option in options:
        if option.lower() == value.strip().lower():
            return option
    raise ToolError("bad_input", f"No {what} is called that. Use one of: {', '.join(options)}.")


def open_slots(total_cards: int) -> int:
    return max(0, DECK_SIZE - total_cards)


def health_checks(checks: list[HealthCheck], total_cards: int) -> list[HealthCheck]:
    """The checks that say something: "exactly 100 cards" always fails while the deck still has open slots."""
    return [h for h in checks if not (h.id.value == "card_count" and open_slots(total_cards))]
