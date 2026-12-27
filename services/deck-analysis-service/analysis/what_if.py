"""Before and after: the deck as it is against the deck with some cards added and cut. Nothing is stored.

Both sides go through service.compute() with the same intent and settings, so only the cards differ. No AI is
called: an added card has the AI tags only if the AI has looked at it before.
"""

from __future__ import annotations

from collections import Counter

from mtg_common.analysis_models import (
    AnalyseRequest,
    Board,
    DeckAnalysis,
    DeckCardInput,
    DeckMeasures,
    WhatIfRequest,
    WhatIfResult,
)

from analysis import service, strength
from analysis.rules import Rules


class ChangeError(ValueError):
    """The request asks for a change this deck can't make. The message is shown to the user."""


def changed_cards(analysis: DeckAnalysis, add: list[str], cut: list[str]) -> list[DeckCardInput]:
    """The deck's cards after the changes. An added card leaves the maybeboard."""
    in_deck = {c.oracle_id: c for c in analysis.cards if c.board != Board.maybe}
    for oracle_id, count in Counter(add).items():
        if oracle_id in in_deck:
            raise ChangeError(f"{in_deck[oracle_id].name} is already in the deck.")
        if count > 1:
            raise ChangeError("A card can only be added once.")
    cuts = Counter(cut)
    for oracle_id, count in cuts.items():
        card = in_deck.get(oracle_id)
        if card is None:
            raise ChangeError(f"A card to cut isn't in the deck: {oracle_id}.")
        if card.board == Board.commander:
            raise ChangeError(f"{card.name} is the commander and can't be cut.")
        if count > card.qty:
            raise ChangeError(f"The deck has only {card.qty} of {card.name}.")
    out = []
    for card in analysis.cards:
        maybe = card.board == Board.maybe
        qty = card.qty if maybe else card.qty - cuts[card.oracle_id]
        if qty > 0 and not (maybe and card.oracle_id in add):
            out.append(DeckCardInput(oracle_id=card.oracle_id, qty=qty, board=card.board))
    return out + [DeckCardInput(oracle_id=i, qty=1, board=Board.main) for i in add]


def _raw_synergy(analysis: DeckAnalysis) -> dict[str, int]:
    partners = strength.partner_strengths(analysis.edges)
    return {i: strength.raw_score(p) for i, p in partners.items()}


def _spells(analysis: DeckAnalysis):
    return [c for c in analysis.cards if c.board != Board.maybe and c.group.value != "Land"]


def _measures(analysis: DeckAnalysis, raw: dict[str, int], top: int) -> DeckMeasures:
    spells = _spells(analysis)
    count = sum(c.qty for c in spells)
    # As the Deck page averages it, but both sides on the scale of the deck as it is. On its own scale, adding
    # one very strong card would lower every other card's score, and so the average.
    average = sum(round(100 * raw.get(c.oracle_id, 0) / top) * c.qty for c in spells) / count if count and top else 0
    return DeckMeasures(
        total_cards=analysis.stats.total_cards,
        lands=analysis.stats.lands,
        avg_mana_value=analysis.stats.avg_mana_value,
        bracket=analysis.bracket.estimate,
        bracket_name=analysis.bracket.estimate_name.value,
        game_changers=sum(c.qty for c in analysis.cards if c.board != Board.maybe and c.game_changer),
        power=analysis.power.score,
        synergy=round(average, 1),
        engine_cards=sum(c.qty for c in spells if c.links > 0),
        combos=len(analysis.bracket.combos),
        health=analysis.health,
        deck_themes=analysis.deck_themes or [],
        bracket_reasons=[f"{r.name}: {r.detail}" for r in analysis.bracket.rules if r.floor is not None],
    )


def compare(conn, analysis: DeckAnalysis, request: WhatIfRequest, rules: Rules, weights: dict) -> WhatIfResult:
    def run(cards: list[DeckCardInput]) -> DeckAnalysis:
        return service.compute(conn, AnalyseRequest(
            deck_version_id=analysis.deck_version_id, cards=cards, intent=request.intent, settings=request.settings,
        ), rules, weights)[0]

    after_cards = changed_cards(analysis, request.add, request.cut)
    before = run(changed_cards(analysis, [], []))
    after = run(after_cards)
    raw = _raw_synergy(before)
    top = max((raw.get(c.oracle_id, 0) for c in _spells(before)), default=0)
    return WhatIfResult(
        deck_version_id=analysis.deck_version_id,
        before=_measures(before, raw, top),
        after=_measures(after, _raw_synergy(after), top),
    )
