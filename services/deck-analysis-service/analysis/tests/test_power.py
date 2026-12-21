"""Tests for the rule-based power score. Pure functions, no database."""

import copy

from analysis.power import score
from analysis.types import PAYOFF, CardTag, DeckCard, DeckCombo
from mtg_common.analysis_models import Id2, Power
from analysis.rules import load_power_weights

EXPECTED = {
    Id2.speed: "Speed",
    Id2.consistency: "Consistency",
    Id2.interaction: "Interaction",
    Id2.win_power: "Win power",
    Id2.mana_base: "Mana base",
    Id2.resilience: "Resilience",
}


def spell(i: int, cmc: float = 3.0, keywords: tuple[str, ...] = (), payoff: bool = False,
          **kwargs) -> DeckCard:
    """A plain creature. keywords are enabler tags; payoff=True adds a payoff tag."""
    tags = [CardTag(keyword=k, role="enabler", source="regex") for k in keywords]
    if payoff:
        tags.append(CardTag(keyword="sac_outlet", role=PAYOFF, source="regex"))
    return DeckCard(
        oracle_id=f"spell{i}",
        name=f"Spell {i:03d}",
        qty=1,
        board="main",
        type_line="Creature — Human",
        cmc=cmc,
        tags=tags,
        **kwargs,
    )


def land(i: int, qty: int = 1) -> DeckCard:
    return DeckCard(oracle_id=f"land{i}", name=f"Land {i:03d}", qty=qty, board="main",
                    type_line="Basic Land — Forest", cmc=0.0)


def make_deck(special: list[DeckCard], lands: int = 36, filler_cmc: float = 3.0) -> list[DeckCard]:
    """The given cards plus plain creatures and lands, to reach 100 cards."""
    filler_count = 100 - len(special) - lands
    fillers = [spell(1000 + i, cmc=filler_cmc) for i in range(filler_count)]
    return special + fillers + [land(i) for i in range(lands)]


def sub(power: Power, sub_id: Id2):
    return next(s for s in power.subscores if s.id == sub_id)


def test_score_is_within_band_for_every_bracket():
    weights = load_power_weights()
    deck = make_deck([spell(1, keywords=("ramp", "tutor", "removal", "recursion"))])
    for bracket in range(1, 6):
        power = score(deck, [], bracket, weights)
        assert power.band.min <= power.score <= power.band.max


def test_editing_a_weight_changes_raw_score():
    weights = load_power_weights()
    combo_cards = [spell(1), spell(2)]
    deck = make_deck(combo_cards)
    combos = [DeckCombo(id="c", card_count=2, oracle_ids=("spell1", "spell2"))]
    base = score(deck, combos, 4, weights)
    edited = copy.deepcopy(weights)
    edited["weights"]["win_power"] = 5.0
    changed = score(deck, combos, 4, edited)
    assert changed.raw_score != base.raw_score


def test_mana_base_is_10_at_36_lands_and_6_at_32():
    weights = load_power_weights()
    at_36 = score(make_deck([], lands=36), [], 3, weights)
    at_32 = score(make_deck([], lands=32), [], 3, weights)
    assert sub(at_36, Id2.mana_base).value == 10
    assert sub(at_32, Id2.mana_base).value == 6


def test_subscores_never_exceed_10_and_ids_and_names_match():
    weights = load_power_weights()
    many = [spell(i, cmc=1.0, keywords=("ramp", "tutor", "draw", "removal", "wipe", "recursion"),
                  payoff=True) for i in range(1, 30)]
    deck = make_deck(many, lands=40)
    combos = [DeckCombo(id=f"c{i}", card_count=2, oracle_ids=(f"spell{i}", f"spell{i + 1}"))
              for i in range(1, 10)]
    power = score(deck, combos, 5, weights)
    assert {s.id: s.name for s in power.subscores} == EXPECTED
    assert len(power.subscores) == 6
    for s in power.subscores:
        assert 0 <= s.value <= 10
        assert len(s.drivers) <= 5


def test_speed_is_10_for_low_curve_and_0_for_high_curve():
    weights = load_power_weights()
    low = score(make_deck([spell(i, cmc=2.0) for i in range(1, 4)], filler_cmc=2.0), [], 2, weights)
    high = score(make_deck([spell(i, cmc=6.0) for i in range(1, 4)], filler_cmc=6.0), [], 2, weights)
    assert sub(low, Id2.speed).value == 10
    assert sub(high, Id2.speed).value == 0


def test_win_power_drivers_list_combo_cards_first():
    weights = load_power_weights()
    deck = make_deck([spell(1), spell(2, game_changer=True)])
    combos = [DeckCombo(id="c", card_count=2, oracle_ids=("spell1", "spell0"))]
    power = score(deck, combos, 4, weights)
    drivers = sub(power, Id2.win_power).drivers
    assert drivers[0] == "spell1"
    assert "spell2" in drivers


def test_outputs_dump_cleanly_to_json():
    weights = load_power_weights()
    power = score(make_deck([spell(1, keywords=("draw",))]), [], 3, weights)
    assert isinstance(power, Power)
    dumped = power.model_dump(mode="json")
    assert dumped["source"] == "rules"
    assert dumped["band"] == {"min": 5.0, "max": 7.0}


def test_mana_base_uses_the_deck_land_range():
    from analysis.deck import land_range

    # Average mana value 3.0 gives target 36 and range 34 to 38, and the sub-score follows that range.
    weights = load_power_weights()
    deck36 = make_deck([], lands=36)
    lr = land_range(deck36)
    assert (lr.low, lr.high) == (34, 38)
    assert sub(score(deck36, [], 3, weights), Id2.mana_base).value == 10
    assert sub(score(make_deck([], lands=33), [], 3, weights), Id2.mana_base).value == 8
