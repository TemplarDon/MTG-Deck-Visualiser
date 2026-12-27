"""Noticing that the deck's list changed between two questions, and saying how. Written by code; no AI is asked."""

from __future__ import annotations

from typing import Any

from mtg_common.analysis_models import DeckAnalysis

MOST_NAMES = 40       # per side; a whole new list would drown the question


def state_of(analysis: DeckAnalysis, synergy: int) -> dict[str, Any]:
    """What is kept with the conversation to compare the next question's deck with."""
    deck = [c for c in analysis.cards if c.board.value != "maybe"]
    return {"cards": {c.oracle_id: [c.name, c.qty] for c in deck},
            "commanders": sorted(c.name for c in deck if c.board.value == "commander"),
            "figures": {"cards": analysis.stats.total_cards, "bracket": analysis.bracket.estimate,
                        "power": analysis.power.score, "synergy": synergy}}


def compare(before: dict[str, Any] | None, after: dict[str, Any]) -> dict[str, Any] | None:
    """None when the list is the same, also when only the app's figures for it moved."""
    if before is None or (before["cards"], before["commanders"]) == (after["cards"], after["commanders"]):
        return None

    def more(one: dict, other: dict) -> list[dict]:
        extra = [{"oracle_id": i, "name": name, "qty": qty - other.get(i, [name, 0])[1]} for i, (name, qty) in one.items()]
        return sorted((c for c in extra if c["qty"] > 0), key=lambda c: c["name"])
    change = {"added": more(after["cards"], before["cards"]), "removed": more(before["cards"], after["cards"]),
              "before": before["figures"], "after": after["figures"]}
    if before["commanders"] != after["commanders"]:
        change["commanders"] = after["commanders"]
    return change if change["added"] or change["removed"] or "commanders" in change else None


def describe(change: dict[str, Any]) -> str:
    """The note the AI reads."""
    def names(cards: list[dict]) -> str:
        shown = ", ".join(f"{c['qty']}x {c['name']}" if c["qty"] > 1 else c["name"] for c in cards[:MOST_NAMES])
        return shown + (f" and {len(cards) - MOST_NAMES} more" if len(cards) > MOST_NAMES else "")
    parts = ["The deck's list was changed here. Everything before this was about the old list."]
    if "commanders" in change:
        parts.append(f"Commander now: {', '.join(change['commanders']) or 'none'}.")
    parts += [f"{word}: {names(cards)}." for word, cards in (("Added", change["added"]), ("Removed", change["removed"])) if cards]
    moved = [f"{k} {v} to {change['after'][k]}" for k, v in change["before"].items() if v != change["after"][k]]
    if moved:
        parts.append(f"Figures: {', '.join(moved)}.")
    same = [f"{k} {v}" for k, v in change["before"].items() if v == change["after"][k]]
    if same:
        parts.append(f"Unchanged: {', '.join(same)}.")
    return " ".join(parts)
