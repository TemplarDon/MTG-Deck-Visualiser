"""Creature type synergy made per deck from the typal- Oracle Tags."""

from __future__ import annotations

import os
from pathlib import Path

from analysis import rules, synergy, typal
from analysis.tagging import tag_card
from analysis.types import ENABLER, PAYOFF
from analysis.tests.test_strength import _card

CONFIG = {"relation_weight": 2, "color": "#d4a94f", "ignore": ["choose"], "min_creature_share": 0.5}


def _deck():
    staff = _card("staff", {}, "Equip Wizard {1}", "Artifact — Equipment")
    staff.oracle_tags = {"typal-wizard", "typal-choose", "typal-non-human"}
    mage = _card("mage", {}, "", "Creature — Human Wizard")
    other = _card("mage2", {}, "", "Creature — Merfolk Wizard")
    elf = _card("elf", {}, "", "Creature — Elf Druid")
    maker = _card("maker", {}, "Create a 2/2 blue Wizard creature token.", "Sorcery")
    shifter = _card("shifter", {}, "Changeling", "Creature — Shapeshifter")
    return [staff, mage, other, elf, maker, shifter]


def test_a_type_payoff_links_to_members_only():
    cards = _deck()
    extended, themes = typal.apply(cards, rules.load(), CONFIG)
    assert [t["name"] for t in themes] == ["Wizard typal"]
    pairs = {frozenset((e.a, e.b)) for e in synergy.edges(cards, extended) if e.keyword_a == "typal_wizard"}
    # Every member links to the staff; two Wizards don't link to each other, and the Elf links to nothing.
    assert pairs == {frozenset(("staff", m)) for m in ("mage", "mage2", "maker", "shifter")}
    assert extended.relation_weight("typal_wizard", "typal_wizard") == 2


def _wizard_deck(wizards: int, others: int):
    """A Staff that pays off Wizards, plus creatures: `wizards` Wizards and `others` Elves."""
    staff = _card("staff", {}, "Equip Wizard {1}", "Artifact — Equipment")
    staff.oracle_tags = {"typal-wizard"}
    cards = [staff]
    cards += [_card(f"w{i}", {}, "", "Creature — Human Wizard") for i in range(wizards)]
    cards += [_card(f"e{i}", {}, "", "Creature — Elf Druid") for i in range(others)]
    return cards


def test_a_type_under_half_the_creatures_keeps_its_links_but_no_theme():
    cards = _wizard_deck(wizards=2, others=3)  # 2 of 5 creatures is 40%
    extended, themes = typal.apply(cards, rules.load(), CONFIG)
    assert themes == []
    assert "typal_wizard" in extended.keyword_ids()
    pairs = {frozenset((e.a, e.b)) for e in synergy.edges(cards, extended) if e.keyword_a == "typal_wizard"}
    assert pairs == {frozenset(("staff", "w0")), frozenset(("staff", "w1"))}


def test_a_type_at_half_the_creatures_gets_a_theme():
    cards = _wizard_deck(wizards=2, others=2)  # 2 of 4 creatures is 50%
    _, themes = typal.apply(cards, rules.load(), CONFIG)
    assert [t["name"] for t in themes] == ["Wizard typal"]


def test_a_type_with_no_member_in_the_deck_adds_nothing():
    staff, elf = _deck()[0], _deck()[3]
    before = rules.load()
    after, themes = typal.apply([staff, elf], before, CONFIG)
    assert after is before and themes == [] and staff.tags == []


def test_theft_links_a_payoff_to_an_enabler_and_one_card_can_be_both():
    live = rules.load(Path(os.environ["LIVE_RULES_DIR"]) / "keywords.yaml")
    text = "Whenever you cast a spell you don't own, create a token."
    roles = {(t.keyword, t.role) for t in tag_card("Tasha", "Creature", text, {"theft-cast"}, live)}
    assert {("theft", ENABLER), ("theft", PAYOFF)} <= roles
    cards = [_card("both", {"theft": "enabler+payoff"}), _card("e1", {"theft": ENABLER}), _card("e2", {"theft": ENABLER})]
    pairs = {frozenset((e.a, e.b)) for e in synergy.edges(cards, live)}
    assert pairs == {frozenset(("both", "e1")), frozenset(("both", "e2"))}


def test_the_filled_in_roles_are_detected():
    live = rules.load(Path(os.environ["LIVE_RULES_DIR"]) / "keywords.yaml")

    def roles(keyword, text="", type_line="Creature", tags=frozenset()):
        return {t.role for t in tag_card("Test Name", type_line, text, set(tags), live) if t.keyword == keyword}

    assert roles("legends", type_line="Legendary Creature — Human") == {ENABLER}
    assert roles("goad", tags={"synergy-goad"}) == {PAYOFF}
    assert roles("mill_opponents", "This creature gets +1/+1 for each card in your opponents' graveyards.") == {PAYOFF}
    assert roles("poison", "Corrupted — As long as an opponent has three or more poison counters, draw.") == {PAYOFF}
    assert roles("poison", "Whenever this deals damage, that player gets a poison counter.") == {ENABLER}
    assert {"legends", "goad", "mill_opponents", "poison", "theft"} <= live.payoff_links
