"""Which deck cards to consider cutting, as a list of its own: a cut is not tied to any suggested card. Pure functions.

A card is worth keeping for the themes it supports, the job it does and how it works with the rest of the deck
(see suggest.keep_values). The least useful cards come first. Never the commander, a land or part of a complete
combo, and cutting the whole list never takes ramp, card draw or removal below its health minimum.
"""

from __future__ import annotations

from analysis import deck
from analysis.rules import load_thresholds
from analysis.types import DeckCard, DeckCombo


def rank_cuts(cards: list[DeckCard], combos: list[DeckCombo], keep: dict[str, float], first: set[str],
              over: set[str], short: set[str], config: dict) -> list[DeckCard]:
    """The cards to consider cutting, best first.

    keep: oracle_id -> how much the card is worth keeping. first: cards that break the target bracket or a deck
    rule, which go before any other. over, short: the cards on the oversupplied and the missing side of the
    deck's gaps.
    """
    limits = load_thresholds()["health"]
    spells = deck.synergy_cards(cards)
    left = {job: sum(job in c.keywords() for c in spells) for job in ("ramp", "draw", "removal")}
    in_combo = {i for c in combos for i in c.oracle_ids}

    def order(card: DeckCard):
        value = keep[card.oracle_id]
        if card.oracle_id in over - short:
            value *= config["oversupplied_factor"]
        elif card.oracle_id in short - over:
            value /= config["oversupplied_factor"]
        return (card.oracle_id not in first, value, -card.cmc, card.name)

    out: list[DeckCard] = []
    for card in sorted((c for c in spells if c.board != "commander" and c.oracle_id not in in_combo), key=order):
        if len(out) == config["max_cuts"]:
            break
        jobs = left.keys() & card.keywords()
        if any(left[job] <= limits[f"{job}_min"] for job in jobs):
            continue
        for job in jobs:
            left[job] -= 1
        out.append(card)
    return out
