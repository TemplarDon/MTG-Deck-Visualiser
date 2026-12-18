"""Checks on the live keyword list (config/rules/keywords.yaml), separate from the pinned unit-test rules."""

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
    ("Seedborn Muse", "Creature — Spirit", "Untap all permanents you control during each other player's untap step.", "untap"),
    ("Llanowar Elves", "Creature — Elf Druid", "{T}: Add {G}.", "tap_ability"),
    ("Icy Manipulator", "Artifact", "{1}, {T}: Tap target artifact, creature, or land.", "tapper"),
    ("Springleaf Drum", "Artifact", "{T}, Tap an untapped creature you control: Add one mana of any color.", "tap_fuel"),
    ("Mind Twist", "Sorcery", "Target player discards X cards at random.", "hand_attack"),
    ("Waste Not", "Enchantment", "Whenever an opponent discards a creature card, create a 2/2 black Zombie creature token.", "hand_attack"),
    ("Spark Double", "Creature — Illusion", "You may have Spark Double enter as a copy of a creature or planeswalker you control, except it enters with an additional +1/+1 counter on it if it's a creature, it enters with an additional loyalty counter on it if it's a planeswalker, and it isn't legendary.", "clone"),
    ("Whitemane Lion", "Creature — Cat", "Flash\nWhen Whitemane Lion enters, return a creature you control to its owner's hand.", "self_bounce"),
    ("Impact Tremors", "Enchantment", "Whenever a creature you control enters, Impact Tremors deals 1 damage to each opponent.", "creaturefall"),
    ("Impact Tremors", "Enchantment", "Whenever a creature you control enters, Impact Tremors deals 1 damage to each opponent.", "burn"),
    ("Light Up the Stage", "Sorcery", "Spectacle {R}\nExile the top two cards of your library. Until the end of your next turn, you may play those cards.", "impulse_draw"),
    ("Disrupt Decorum", "Sorcery", "Goad all creatures you don't control.", "goad"),
    ("Doubling Season", "Enchantment", "If an effect would create one or more tokens under your control, it creates twice that many of those tokens instead.\nIf an effect would put one or more counters on a permanent you control, it puts twice that many of those counters on that permanent instead.", "doublers"),
    ("Harnessed Lightning", "Instant", "Choose target creature. You get {E}{E}{E}, then you may pay any amount of {E}. Harnessed Lightning deals that much damage to that creature.", "energy"),
])
def test_live_rules_tag_known_cards(live, name, type_line, text, expected):
    tags = tagging.tag_card(name, type_line, text, set(), live)
    assert expected in {t.keyword for t in tags}


def test_lands_are_not_tap_ability_payoffs(live):
    tags = tagging.tag_card("Command Tower", "Land", "{T}: Add one mana of any color in your commander's color identity.", set(), live)
    assert "tap_ability" not in {t.keyword for t in tags}


def test_every_keyword_has_info_popup_text(live):
    for k in live.body["keywords"]:
        assert k.get("description") or k.get("definition"), k["id"]
        assert k.get("enabler_description"), k["id"]
        assert k.get("payoff_description"), k["id"]


def test_every_live_relation_has_a_weight_from_1_to_3(live):
    assert len(live.relation_weights) == len(live.relations)
    assert set(live.relation_weights.values()) <= {1, 2, 3}
    assert live.relation_weight("sac_outlet", "dies_trigger") == 3
