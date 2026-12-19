"""Creature type synergy made per deck from the typal- Oracle Tags."""

from __future__ import annotations

from analysis import rules, synergy, typal
from analysis.tests.test_strength import _card

CONFIG = {"relation_weight": 2, "color": "#d4a94f", "ignore": ["choose"]}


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


def test_a_type_with_no_member_in_the_deck_adds_nothing():
    staff, elf = _deck()[0], _deck()[3]
    before = rules.load()
    after, themes = typal.apply([staff, elf], before, CONFIG)
    assert after is before and themes == [] and staff.tags == []
