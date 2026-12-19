"""Tests for the Commander Bracket estimate and card badges. Pure functions, no database."""

import pytest

from analysis.bracket import badges, estimate
from analysis.types import EXTRA_TURN, MASS_LAND_DENIAL, DeckCard, DeckCombo
from mtg_common.analysis_models import (
    AnalysisSettings,
    Badge,
    Bracket,
    ComboTiming,
    EstimateName,
    Id1,
    Intent,
    Status3,
    WinTurn,
)

SETTINGS = AnalysisSettings(extra_turn_threshold=2)


def spell(i: int, name: str | None = None, **kwargs) -> DeckCard:
    """A plain non-land main-deck creature."""
    return DeckCard(
        oracle_id=f"spell{i}",
        name=name or f"Spell {i:03d}",
        qty=1,
        board=kwargs.pop("board", "main"),
        type_line="Creature — Human",
        cmc=kwargs.pop("cmc", 3.0),
        **kwargs,
    )


def land(i: int, qty: int = 1) -> DeckCard:
    return DeckCard(oracle_id=f"land{i}", name=f"Land {i:03d}", qty=qty, board="main",
                    type_line="Basic Land — Forest", cmc=0.0)


def make_deck(special: list[DeckCard], lands: int = 36) -> list[DeckCard]:
    """The given cards plus plain creatures and lands, to reach 100 cards."""
    filler_count = 100 - len(special) - lands
    fillers = [spell(1000 + i) for i in range(filler_count)]
    land_cards = [land(i) for i in range(lands)]
    return special + fillers + land_cards


def gc(i: int) -> DeckCard:
    return spell(i, name=f"Game Changer {i}", game_changer=True)


def combo(combo_id: str, card_count: int, *oracle_ids: str, description: str | None = None) -> DeckCombo:
    return DeckCombo(id=combo_id, card_count=card_count, oracle_ids=tuple(oracle_ids),
                     description=description)


def rule(bracket: Bracket, rule_id: Id1):
    return next(r for r in bracket.rules if r.id == rule_id)


def test_empty_deck_is_bracket_2_and_every_rule_clear():
    result = estimate(make_deck([]), [], Intent(), SETTINGS)
    assert result.estimate == 2
    assert result.estimate_name == EstimateName.Battlecruiser
    assert all(r.status == Status3.clear for r in result.rules)
    assert [r.id for r in result.rules] == [
        Id1.game_changers, Id1.fast_mana, Id1.mass_land_denial, Id1.extra_turns, Id1.two_card_combos, Id1.legality,
    ]


def test_two_game_changers_give_bracket_3():
    cards = make_deck([gc(1), gc(2)])
    result = estimate(cards, [], Intent(), SETTINGS)
    assert result.estimate == 3
    assert rule(result, Id1.game_changers).floor == 3


def test_four_game_changers_give_bracket_4_with_all_listed():
    gcs = [gc(i) for i in range(1, 5)]
    result = estimate(make_deck(gcs), [], Intent(), SETTINGS)
    assert result.estimate == 4
    gc_rule = rule(result, Id1.game_changers)
    assert gc_rule.status == Status3.raises
    assert sorted(gc_rule.oracle_ids) == sorted(c.oracle_id for c in gcs)


@pytest.mark.parametrize("count, expected", [(3, 3), (6, 4), (7, 5)])
def test_game_changer_count_limits(count, expected):
    result = estimate(make_deck([gc(i) for i in range(1, count + 1)]), [], Intent(), SETTINGS)
    assert result.estimate == expected


@pytest.mark.parametrize("count, expected", [(1, 4), (3, 4), (4, 5)])
def test_fast_mana_game_changers(count, expected):
    names = ["Mana Vault", "Chrome Mox", "Mox Diamond", "Ancient Tomb"][:count]
    cards = [spell(i, name=name, game_changer=True) for i, name in enumerate(names, 1)]
    result = estimate(make_deck(cards), [], Intent(), SETTINGS)
    assert result.estimate == expected
    assert rule(result, Id1.fast_mana).floor == expected


def test_two_card_combo_gives_bracket_4():
    cards = make_deck([spell(1, "Alpha"), spell(2, "Beta")])
    result = estimate(cards, [combo("c2", 2, "spell1", "spell2")], Intent(), SETTINGS)
    assert result.estimate == 4
    two = rule(result, Id1.two_card_combos)
    assert two.status == Status3.raises
    assert two.oracle_ids == ["spell1", "spell2"]
    assert result.combos[0].oracle_ids == ["spell1", "spell2"]


def test_three_card_combo_only_gives_bracket_2_and_is_named_in_detail():
    cards = make_deck([spell(1), spell(2), spell(3)])
    result = estimate(cards, [combo("c3", 3, "spell1", "spell2", "spell3",
                                    description="Triple loop")], Intent(), SETTINGS)
    assert result.estimate == 2
    two = rule(result, Id1.two_card_combos)
    assert two.status == Status3.clear
    assert two.floor is None
    assert "Triple loop" in two.detail


def test_one_extra_turn_card_with_threshold_2_does_not_raise():
    cards = make_deck([spell(1)])
    cards[0].signals = {EXTRA_TURN}
    result = estimate(cards, [], Intent(), AnalysisSettings(extra_turn_threshold=2))
    assert result.estimate == 2
    assert rule(result, Id1.extra_turns).status == Status3.clear


def test_two_extra_turn_cards_with_threshold_2_give_4():
    cards = make_deck([spell(1), spell(2)])
    cards[0].signals = {EXTRA_TURN}
    cards[1].signals = {EXTRA_TURN}
    result = estimate(cards, [], Intent(), AnalysisSettings(extra_turn_threshold=2))
    assert result.estimate == 4


def test_two_extra_turn_cards_with_threshold_3_do_not_raise():
    cards = make_deck([spell(1), spell(2)])
    cards[0].signals = {EXTRA_TURN}
    cards[1].signals = {EXTRA_TURN}
    result = estimate(cards, [], Intent(), AnalysisSettings(extra_turn_threshold=3))
    assert result.estimate == 2


def test_one_mass_land_denial_card_gives_5():
    cards = make_deck([spell(1)])
    cards[0].signals = {MASS_LAND_DENIAL}
    result = estimate(cards, [], Intent(), SETTINGS)
    assert result.estimate == 5
    assert rule(result, Id1.mass_land_denial).status == Status3.raises


def test_illegal_card_fails_legality_and_keeps_estimate():
    cards = make_deck([spell(1, legal_commander=False)])
    result = estimate(cards, [], Intent(), SETTINGS)
    assert rule(result, Id1.legality).status == Status3.fail
    assert rule(result, Id1.legality).floor is None
    assert result.estimate == 2


def test_target_3_with_four_game_changers_cuts_them():
    gcs = [gc(i) for i in range(1, 5)]
    result = estimate(make_deck(gcs), [], Intent(target_bracket=3), SETTINGS)
    assert result.over_by == 1
    assert result.cards_to_cut == sorted(c.oracle_id for c in gcs)


def test_target_4_with_four_game_changers_has_no_cuts():
    gcs = [gc(i) for i in range(1, 5)]
    result = estimate(make_deck(gcs), [], Intent(target_bracket=4), SETTINGS)
    assert result.over_by == 0
    assert result.cards_to_cut == []


def test_cuts_are_sorted_by_card_name_without_duplicates():
    # Two rules flag the same card (a GC that is also in a two-card combo).
    shared = spell(1, "Zeta", game_changer=True)
    other = spell(2, "Alpha", game_changer=True)
    cards = make_deck([shared, other])
    result = estimate(cards, [combo("c", 2, "spell1", "spell2")], Intent(target_bracket=3), SETTINGS)
    assert result.cards_to_cut == ["spell2", "spell1"]


def test_cedh_intent_lifts_4_to_5():
    gcs = [gc(i) for i in range(1, 5)]
    result = estimate(make_deck(gcs), [], Intent(is_cedh=True), SETTINGS)
    assert result.estimate == 5
    assert result.estimate_name == EstimateName.Unlimited


def test_win_turn_by_4_lifts_2_to_4():
    result = estimate(make_deck([]), [], Intent(win_turn=WinTurn.by_4), SETTINGS)
    assert result.estimate == 4


def test_target_1_with_no_raises_gives_estimate_1():
    result = estimate(make_deck([]), [], Intent(target_bracket=1), SETTINGS)
    assert result.estimate == 1
    assert result.estimate_name == EstimateName.Exhibition


def test_nothing_lowers_a_floor():
    gcs = [gc(i) for i in range(1, 5)]
    result = estimate(make_deck(gcs), [], Intent(target_bracket=1, win_turn=WinTurn.field_5_6),
                      SETTINGS)
    assert result.estimate == 4


def test_unknowns_include_win_turn_sentence_when_win_turn_is_none():
    result = estimate(make_deck([]), [], Intent(), SETTINGS)
    assert "Your typical win turn." in result.unknowns


def test_unknowns_include_combo_timing_only_when_combos_present_and_unset():
    with_combo = estimate(make_deck([spell(1), spell(2)]), [combo("c", 2, "spell1", "spell2")],
                          Intent(), SETTINGS)
    assert "When you go for the combo." in with_combo.unknowns
    timed = estimate(make_deck([spell(1), spell(2)]), [combo("c", 2, "spell1", "spell2")],
                     Intent(combo_timing=ComboTiming.early), SETTINGS)
    assert "When you go for the combo." not in timed.unknowns


def test_cedh_unknown_only_at_bracket_4_or_more():
    low = estimate(make_deck([]), [], Intent(), SETTINGS)
    assert "Whether it's built for competitive (cEDH) play." not in low.unknowns
    high = estimate(make_deck([gc(i) for i in range(1, 5)]), [], Intent(), SETTINGS)
    assert "Whether it's built for competitive (cEDH) play." in high.unknowns


def test_maybe_board_cards_do_not_count():
    maybe = spell(1, game_changer=True, board="maybe")
    result = estimate(make_deck([maybe]), [], Intent(), SETTINGS)
    assert result.estimate == 2
    assert rule(result, Id1.game_changers).oracle_ids == []


def test_badges_gc_in_two_card_combo_gets_gc_and_combo():
    card = spell(1, game_changer=True)
    result = badges([card], [combo("c", 2, "spell1", "spell2")])
    assert result["spell1"] == [Badge.GC, Badge.COMBO]


def test_badges_maybe_board_gc_still_gets_gc():
    card = spell(1, game_changer=True, board="maybe")
    result = badges([card], [])
    assert result["spell1"] == [Badge.GC]


def test_badges_mld_and_xt_follow_gc_and_combo_in_order():
    card = spell(1, game_changer=True)
    card.signals = {MASS_LAND_DENIAL, EXTRA_TURN}
    result = badges([card], [combo("c", 2, "spell1", "spell2")])
    assert result["spell1"] == [Badge.GC, Badge.COMBO, Badge.MLD, Badge.XT]


def test_bracket_model_dumps_cleanly_to_json():
    gcs = [gc(i) for i in range(1, 5)]
    result = estimate(make_deck(gcs), [combo("c", 2, "spell1", "spell2")], Intent(target_bracket=3),
                      SETTINGS)
    assert isinstance(result, Bracket)
    dumped = result.model_dump(mode="json")
    assert dumped["estimate_name"] == "High-Power"
    assert dumped["rules"][0]["status"] == "raises"
