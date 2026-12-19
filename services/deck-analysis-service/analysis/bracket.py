"""Commander Bracket estimate with card-level reasons, plus per-card badges.

Pure functions: no database, no HTTP. Deck cards are the commander and main board cards;
maybe-board cards never count towards the estimate (but do get badges).
"""

from __future__ import annotations

from analysis.rules import load_thresholds
from analysis.types import EXTRA_TURN, MASS_LAND_DENIAL, DeckCard, DeckCombo
from mtg_common.analysis_models import (
    AnalysisSettings,
    Badge,
    Bracket,
    BracketRule,
    Combo,
    EstimateName,
    Id1,
    Intent,
    Source2,
    Status3,
    WinTurn,
)

BRACKET_NAMES = {
    1: EstimateName.Exhibition,
    2: EstimateName.Battlecruiser,
    3: EstimateName.Clash,
    4: EstimateName.High_Power,
    5: EstimateName.Unlimited,
}


def _plural(n: int, word: str) -> str:
    """'1 card' / '4 cards' style count."""
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _names_by_id(cards: list[DeckCard]) -> dict[str, str]:
    return {c.oracle_id: c.name for c in cards}


def _sorted_ids(oracle_ids: set[str] | list[str], names: dict[str, str]) -> list[str]:
    """Distinct oracle ids sorted by card name (falls back to the id when a name is unknown)."""
    return sorted(set(oracle_ids), key=lambda oid: (names.get(oid, oid), oid))


def _rule(rule_id: Id1, name: str, value: str, status: Status3, floor: int | None,
          detail: str, oracle_ids: list[str]) -> BracketRule:
    return BracketRule(id=rule_id, name=name, value=value, status=status, floor=floor,
                       detail=detail, oracle_ids=oracle_ids)


def _game_changers_rule(deck: list[DeckCard], names: dict[str, str], limits: dict) -> BracketRule:
    ids = _sorted_ids([c.oracle_id for c in deck if c.game_changer], names)
    n = len(ids)
    if n == 0:
        return _rule(Id1.game_changers, "Game Changers", "none", Status3.clear, None,
                     "No Game Changers.", ids)
    at_3, at_4 = limits["game_changers_at_3"], limits["game_changers_at_4"]
    floor = 3 if n <= at_3 else 4 if n <= at_4 else 5
    detail = f"{_plural(n, 'Game Changer')}. Bracket 3 allows up to {at_3}, Bracket 4 up to {at_4}."
    return _rule(Id1.game_changers, "Game Changers", _plural(n, "card"), Status3.raises,
                 floor, detail, ids)


def _fast_mana_rule(deck: list[DeckCard], names: dict[str, str], limits: dict) -> BracketRule:
    fast = set(limits["fast_mana_game_changers"])
    # A double-faced card is listed by its front face.
    ids = _sorted_ids([c.oracle_id for c in deck
                       if c.game_changer and c.name.split(" // ")[0] in fast], names)
    n = len(ids)
    if n == 0:
        return _rule(Id1.fast_mana, "Fast mana Game Changers", "none", Status3.clear, None,
                     "No fast mana Game Changers.", ids)
    at_4 = limits["fast_mana_at_4"]
    detail = f"{_plural(n, 'fast mana Game Changer')}. Bracket 3 allows none, Bracket 4 up to {at_4}."
    return _rule(Id1.fast_mana, "Fast mana Game Changers", _plural(n, "card"), Status3.raises,
                 4 if n <= at_4 else 5, detail, ids)


def _mass_land_denial_rule(deck: list[DeckCard], names: dict[str, str]) -> BracketRule:
    cards = [c for c in deck if MASS_LAND_DENIAL in c.signals]
    ids = _sorted_ids([c.oracle_id for c in cards], names)
    n = len(cards)
    if n == 0:
        return _rule(Id1.mass_land_denial, "Mass land denial", "none", Status3.clear, None,
                     "No mass land denial.", ids)
    detail = f"{_plural(n, 'card')} with mass land denial. Only Bracket 5 allows it."
    return _rule(Id1.mass_land_denial, "Mass land denial", _plural(n, "card"), Status3.raises,
                 5, detail, ids)


def _extra_turns_rule(deck: list[DeckCard], names: dict[str, str],
                      settings: AnalysisSettings) -> BracketRule:
    cards = [c for c in deck if EXTRA_TURN in c.signals]
    ids = _sorted_ids([c.oracle_id for c in cards], names)
    n = len(cards)
    if n == 0:
        return _rule(Id1.extra_turns, "Extra turns", "none", Status3.clear, None,
                     "No extra turn cards.", ids)
    if n < settings.extra_turn_threshold:
        detail = (f"{_plural(n, 'extra turn card')}. Brackets 1 to 3 are fine with this unless you plan "
                  "to take more than one extra turn.")
        return _rule(Id1.extra_turns, "Extra turns", _plural(n, "card"), Status3.clear, None, detail, ids)
    detail = (f"{_plural(n, 'extra turn card')}. Brackets 1 to 3 expect no more than one extra turn, "
              "so this needs Bracket 4.")
    return _rule(Id1.extra_turns, "Extra turns", _plural(n, "card"), Status3.raises,
                 4, detail, ids)


def _two_card_combos_rule(combos: list[DeckCombo], names: dict[str, str]) -> BracketRule:
    two = [c for c in combos if c.card_count == 2]
    three_plus = [c for c in combos if c.card_count >= 3]
    ids = _sorted_ids([oid for c in two for oid in c.oracle_ids], names)

    # Three-card and longer combos never raise the bracket, but they are named in the detail.
    extra = ""
    if three_plus:
        labels = [c.description or c.id for c in three_plus]
        extra = (f" {_plural(len(three_plus), 'three-card combo')} "
                 f"({'; '.join(labels)}) do not raise the bracket.")

    if not two:
        return _rule(Id1.two_card_combos, "Two-card combos", "none", Status3.clear, None,
                     "No two-card combos." + extra, ids)
    detail = f"{_plural(len(two), 'two-card combo')}. Brackets 1 to 3 don't allow them." + extra
    return _rule(Id1.two_card_combos, "Two-card combos", _plural(len(two), "combo"),
                 Status3.raises, 4, detail, ids)


def _legality_rule(deck: list[DeckCard], names: dict[str, str]) -> BracketRule:
    illegal = [c for c in deck if not c.legal_commander]
    ids = _sorted_ids([c.oracle_id for c in illegal], names)
    n = len(illegal)
    if n == 0:
        return _rule(Id1.legality, "Commander legality", "none", Status3.clear, None,
                     "All cards are legal in Commander.", ids)
    detail = f"{_plural(n, 'card')} not legal in Commander."
    return _rule(Id1.legality, "Commander legality", _plural(n, "card"), Status3.fail,
                 None, detail, ids)


def _estimate_value(rules: list[BracketRule], intent: Intent) -> int:
    """Highest floor, default 2; intent can only raise it (or give 1 when nothing raises)."""
    floors = [r.floor for r in rules if r.floor is not None]
    estimate = max(floors, default=2)
    raised = any(r.status == Status3.raises for r in rules)
    if not raised and intent.target_bracket == 1:
        estimate = 1
    if intent.is_cedh is True:
        return max(estimate, 5)
    if intent.win_turn == WinTurn.by_4:
        estimate = max(estimate, 4)
    return estimate


def _unknowns(intent: Intent, combos: list[DeckCombo], estimate: int) -> list[str]:
    out: list[str] = []
    if intent.win_turn is None:
        out.append("Your typical win turn.")
    if combos and intent.combo_timing is None:
        out.append("When you go for the combo.")
    if intent.is_cedh is None and estimate >= 4:
        out.append("Whether it's built for competitive (cEDH) play.")
    return out


def _cards_to_cut(rules: list[BracketRule], target: int | None, over_by: int,
                  names: dict[str, str]) -> list[str]:
    if target is None or over_by == 0:
        return []
    over = [oid for r in rules if r.floor is not None and r.floor > target for oid in r.oracle_ids]
    return _sorted_ids(over, names)


def estimate(cards: list[DeckCard], combos: list[DeckCombo], intent: Intent,
             settings: AnalysisSettings) -> Bracket:
    """Estimate the Commander Bracket of the deck and compare it with the owner's target."""
    deck = [c for c in cards if c.in_deck]
    names = _names_by_id(cards)
    limits = load_thresholds()["bracket"]
    rules = [
        _game_changers_rule(deck, names, limits),
        _fast_mana_rule(deck, names, limits),
        _mass_land_denial_rule(deck, names),
        _extra_turns_rule(deck, names, settings),
        _two_card_combos_rule(combos, names),
        _legality_rule(deck, names),
    ]
    value = _estimate_value(rules, intent)
    target = intent.target_bracket
    over_by = max(0, value - target) if target is not None else 0
    return Bracket(
        estimate=value,
        estimate_name=BRACKET_NAMES[value],
        target=target,
        over_by=over_by,
        cards_to_cut=_cards_to_cut(rules, target, over_by, names),
        rules=rules,
        combos=[_to_combo(c) for c in combos],
        unknowns=_unknowns(intent, combos, value),
        source=Source2.rules,
    )


def _to_combo(combo: DeckCombo) -> Combo:
    return Combo(
        id=combo.id,
        card_count=combo.card_count,
        bracket_tag=combo.bracket_tag,
        produces=list(combo.produces),
        description=combo.description,
        mana_needed=combo.mana_needed,
        oracle_ids=list(combo.oracle_ids),
    )


def badges(cards: list[DeckCard], combos: list[DeckCombo]) -> dict[str, list[Badge]]:
    """Badges for every card, maybe-board included. Order: GC, COMBO, MLD, XT."""
    two_card_ids = {oid for c in combos if c.card_count == 2 for oid in c.oracle_ids}
    out: dict[str, list[Badge]] = {}
    for card in cards:
        marks: list[Badge] = []
        if card.game_changer:
            marks.append(Badge.GC)
        if card.oracle_id in two_card_ids:
            marks.append(Badge.COMBO)
        if MASS_LAND_DENIAL in card.signals:
            marks.append(Badge.MLD)
        if EXTRA_TURN in card.signals:
            marks.append(Badge.XT)
        out[card.oracle_id] = marks
    return out
