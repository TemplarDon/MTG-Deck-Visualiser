"""Balance: the deck's enablers and payoffs for each part of its main themes, and cards to add to either side.

Uses the pairing and ranking of the Engine suggestions (suggest.py), so both pages mean the same by an enabler and a
payoff. It only counts: whether a side is short is the player's call. Nothing is stored and no AI is used.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from mtg_common.analysis_models import (
    AnalysisSettings,
    BalanceCard,
    BalanceCards,
    BalanceCardsRow,
    BalanceRow,
    DeckAnalysis,
    DeckBalance,
    ImageUris,
)

from analysis import rules as rules_module
from analysis import suggest
from analysis.rules import Rules
from analysis.types import DeckCard, DeckCombo


@dataclass(frozen=True)
class Row:
    pairing: suggest.Pairing
    enabler_ids: tuple[str, ...]
    payoff_ids: tuple[str, ...]


def balance_rows(ready: suggest.PreparedDeck, config: dict) -> tuple[list[Row], list[str]]:
    """The rows, biggest theme first and then most cards, and the main themes that have none."""
    spells = [c for c in ready.deck if not c.is_land]
    mains = [t["name"] for t in suggest.main_themes(ready.themes, config)]
    rows = []
    for pairing in suggest.pairings(ready.rules, ready.theme_config, ready.themes, config):
        enablers = tuple(c.oracle_id for c in spells if suggest.enables(c, pairing.feeders))
        payoffs = tuple(c.oracle_id for c in spells if suggest.pays_off(c, pairing.keyword.id, config))
        if pairing.feeders and (enablers or payoffs):
            rows.append(Row(pairing, enablers, payoffs))
    rows.sort(key=lambda r: (mains.index(r.pairing.theme), -len(r.enabler_ids) - len(r.payoff_ids), r.pairing.keyword.id))
    covered = {r.pairing.theme for r in rows}
    return rows, [name for name in mains if name not in covered]


def pick_cards(rows: list[Row], scored: list[suggest.Suggestion], allowed: Callable[[DeckCard], bool],
               config: dict) -> dict[str, tuple[list[DeckCard], list[DeckCard]]]:
    """Keyword id -> the best enablers and the best payoffs to add. Unlike the gaps, a card can be in several rows."""
    def best(fits: Callable[[DeckCard], bool]) -> list[DeckCard]:
        chosen: list[DeckCard] = []
        for item in scored:
            if len(chosen) == config["cards_per_gap"]:
                break
            if not item.card.is_land and fits(item.card) and allowed(item.card):
                chosen.append(item.card)
        return chosen

    return {
        r.pairing.keyword.id: (
            best(lambda c, r=r: suggest.enables(c, r.pairing.feeders)),
            best(lambda c, r=r: suggest.pays_off(c, r.pairing.keyword.id, config)),
        ) for r in rows
    }


def deck_balance(conn, analysis: DeckAnalysis, rules: Rules) -> DeckBalance:
    """The counts. Quick, because it leaves the cards outside the deck alone."""
    config = rules_module.load_suggestion_rules()
    ready = suggest.prepare_deck(conn, suggest.deck_inputs(analysis), rules)
    rows, not_compared = balance_rows(ready, config)
    out = []
    for r in rows:
        feeds, pays = suggest.side_words(r.pairing.keyword.id, r.pairing.keyword.name, config)
        out.append(BalanceRow(
            keyword=r.pairing.keyword.id, title=suggest.row_title(r.pairing.keyword, config), theme=r.pairing.theme,
            enabler_words=feeds, payoff_words=pays, enabler_ids=list(r.enabler_ids), payoff_ids=list(r.payoff_ids)))
    return DeckBalance(deck_version_id=analysis.deck_version_id, rows=out, not_compared=not_compared)


def balance_cards(conn, analysis: DeckAnalysis, combos: list[DeckCombo], ready: suggest.Prepared,
                  trial: list[str], target_bracket: int | None = None,
                  extra_turn_threshold: int | None = None) -> BalanceCards:
    """Cards to add for both sides of every row, and which deck cards are on the cut list. `trial` names cards the
    player is already trying, which may have come from another page: they are returned with the rows they fit."""
    config = rules_module.load_suggestion_rules()
    settings = AnalysisSettings(extra_turn_threshold=extra_turn_threshold or suggest.DEFAULT_EXTRA_TURN_THRESHOLD)
    rows, _ = balance_rows(ready, config)
    allowed = suggest.bracket_guard(conn, ready.deck, combos, target_bracket, settings)
    scored = suggest.score_candidates(ready.candidates, ready.listings, ready.themes, ready.theme_config, config)
    picked = pick_cards(rows, scored, allowed, config)

    wanted = set(trial)
    cards = {c.oracle_id: c for c in ready.candidates if c.oracle_id in wanted}
    cards |= {c.oracle_id: c for sides in picked.values() for side in sides for c in side}
    gaps = suggest.find_gaps(ready.deck, ready.rules, ready.theme_config, ready.themes, config)
    cut = suggest.cards_to_cut(ready, analysis, combos, gaps, target_bracket, settings, config).cards

    def model(card: DeckCard) -> BalanceCard:
        return BalanceCard(
            oracle_id=card.oracle_id, name=card.name,
            image_uris=ImageUris.model_validate(card.image_uris) if card.image_uris else None,
            enabler_of=[r.pairing.keyword.id for r in rows if suggest.enables(card, r.pairing.feeders)],
            payoff_of=[r.pairing.keyword.id for r in rows if suggest.pays_off(card, r.pairing.keyword.id, config)])

    return BalanceCards(
        deck_version_id=analysis.deck_version_id,
        rows=[BalanceCardsRow(keyword=k, enabler_ids=[c.oracle_id for c in enablers], payoff_ids=[c.oracle_id for c in payoffs])
              for k, (enablers, payoffs) in picked.items()],
        cards=[model(c) for c in cards.values()],
        cut_ids=[c.oracle_id for c in cut],
    )
