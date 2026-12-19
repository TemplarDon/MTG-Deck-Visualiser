"""Engine or one-shot, with the reason, and the figures behind each link's strength."""

from __future__ import annotations

from analysis import strength
from analysis.tests.test_strength import _card, _strengths
from analysis.types import ENABLER, PAYOFF


def test_reason_names_the_line_that_made_it_an_engine():
    check = strength.engine_check(_card("a", {}, "Flying\nWhenever a creature dies, draw a card. (Reminder.)"))
    assert check.engine and check.source == "rules_text"
    assert check.match == "Whenever a creature dies, draw a card."


def test_one_shot_reasons():
    spell = strength.engine_check(_card("i", {}, "Draw a card.", "Instant"))
    assert (spell.engine, spell.source, spell.match) == (False, "card_type", "Instant")
    enters = strength.engine_check(_card("m", {}, "Flying\nWhen ~ enters, draw two cards."))
    assert (enters.engine, enters.match) == (False, None)


def test_an_oracle_tag_decides_before_the_text():
    card = _card("t", {}, "When ~ enters, create a token.")
    card.oracle_tags = {"repeatable-creature-tokens"}
    check = strength.engine_check(card)
    assert (check.engine, check.source, check.match) == (True, "oracle_tag", "repeatable-creature-tokens")


def test_a_tag_does_not_make_a_sorcery_an_engine():
    card = _card("s", {}, "Draw.", "Sorcery")
    card.oracle_tags = {"draw-engine"}
    assert not strength.is_engine(card)


def test_each_link_carries_its_figures():
    cards = [_card("o", {"sac_outlet": ENABLER}), _card("d", {"dies_trigger": PAYOFF}, "Draw.", "Sorcery", cmc=5)]
    _, edges = _strengths(cards)
    b = next(e for e in edges if e.a == "o").breakdown
    assert (b.role_fit, b.engine_a, b.engine_b, b.cost_a, b.cost_b) == (1.0, 1.0, 0.35, 1.0, 0.7)
    assert b.value == round(b.relation_weight / 3 * 0.35 * 0.85, 3)
