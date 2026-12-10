"""Checks on the live keyword list (rules/keywords.yaml), separate from the pinned unit-test rules."""

import os
from pathlib import Path

import pytest

from analysis import rules, tagging

LIVE = Path(os.environ["LIVE_RULES_DIR"]) / "keywords.yaml"


@pytest.fixture(scope="module")
def live():
    return rules.load(LIVE)


def test_live_rules_load_and_relations_are_valid(live):
    assert len(live.keywords) >= 40
    ids = set(live.keyword_ids())
    for a, b in live.relations:
        assert a in ids and b in ids
    assert {s.id for s in live.signals} == {"extra_turn", "mass_land_denial"}


def test_every_keyword_has_a_way_to_match(live):
    for k in live.keywords:
        assert k.enabler_patterns or k.payoff_patterns or k.oracle_tags or k.types, k.id


@pytest.mark.parametrize("name,type_line,text,expected", [
    ("Viscera Seer", "Creature — Vampire Wizard", "Sacrifice a creature: Scry 1.", "sac_outlet"),
    ("Blood Artist", "Creature — Vampire", "Whenever Blood Artist or another creature dies, target player loses 1 life and you gain 1 life.", "dies_trigger"),
    ("Soul Warden", "Creature — Human Cleric", "Whenever another creature enters, you gain 1 life.", "lifegain"),
    ("Lightning Bolt", "Instant", "Lightning Bolt deals 3 damage to any target.", "spells"),
    ("Swiftfoot Boots", "Artifact — Equipment", "Equipped creature has hexproof and haste.\nEquip {1}", "equipment_auras"),
    ("Tireless Tracker", "Creature — Human Scout", "Landfall — Whenever a land you control enters, investigate.", "landfall"),
])
def test_live_rules_tag_known_cards(live, name, type_line, text, expected):
    tags = tagging.tag_card(name, type_line, text, set(), live)
    assert expected in {t.keyword for t in tags}
