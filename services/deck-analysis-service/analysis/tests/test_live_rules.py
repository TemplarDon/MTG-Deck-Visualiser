"""Checks on the live keyword list (config/rules/keywords.yaml), separate from the pinned unit-test rules."""

import os
from pathlib import Path

import pytest

from analysis import rules, tagging
from analysis.types import ENABLER, PAYOFF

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


@pytest.mark.parametrize("text, slugs, expected", [
    ("Destroy target nonland permanent. Its controller creates a 1/1 white Human creature token.", set(), False),
    ("When this creature enters, target opponent creates two 3/3 green Centaur creature tokens.", set(), False),
    ("Whenever it deals damage to a player, its controller may create a 1/1 colorless Sliver creature token.", set(), False),
    ("Create a 1/1 white Soldier creature token.", set(), True),
    ("Each player creates a 1/1 white Soldier creature token.", set(), True),
    ("Its controller creates a 1/1 white Spirit creature token. You create a 1/1 white Spirit creature token.", set(), True),
    ("You may have its controller create a 1/1 white Warrior creature token.", {"repeatable-creature-tokens"}, True),
])
def test_tokens_somebody_else_creates_do_not_count(live, text, slugs, expected):
    tags = tagging.tag_card("Test Card", "Instant", text, slugs, live)
    assert any(t.keyword == "creature_tokens" and t.role == ENABLER for t in tags) is expected


def test_treasure_given_away_is_not_treasure_made(live):
    text = "Counter target noncreature spell. Its controller creates two Treasure tokens."
    assert "treasure" not in {t.keyword for t in tagging.tag_card("An Offer", "Instant", text, set(), live)}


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


# Support keywords, and ones that are only ever enablers. They answer threats, find cards or make mana, so
# nothing has to pay them off. Add a keyword here only when that is true of it.
NO_PAYOFF_NEEDED = {
    "cost_reduction", "counterspell", "draw", "evasion", "haste", "protection", "ramp", "removal", "tapper",
    "tutor", "wipe",
}


def _roles(k):
    """The roles the rules can give a card for this keyword."""
    roles = set()
    if k.enabler_patterns:
        roles.add(ENABLER)
    if k.payoff_patterns or k.payoff_oracle_tags:
        roles.add(PAYOFF)
    if k.oracle_tags:
        roles.add(k.oracle_tag_role)
    if k.types:
        roles.add(k.types_role)
    return roles


def _one_sided(live):
    """(keyword, missing role) for each keyword with a side that neither it nor a related keyword detects."""
    roles = {k.id: _roles(k) for k in live.keywords}
    gaps = set()
    for kid, own in roles.items():
        related = {b if a == kid else a for a, b in live.relations if kid in (a, b)}
        for role in (ENABLER, PAYOFF):
            if role not in own and not any(role in roles[r] for r in related):
                gaps.add((kid, role))
    return gaps


def test_every_keyword_has_both_an_enabler_and_a_payoff_side(live):
    gaps = {(kid, role) for kid, role in _one_sided(live) if not (role == PAYOFF and kid in NO_PAYOFF_NEEDED)}
    assert not gaps, f"no card can be tagged for these sides: {sorted(gaps)}"


def test_the_no_payoff_list_is_current(live):
    roles = {k.id: _roles(k) for k in live.keywords}
    assert NO_PAYOFF_NEEDED <= set(roles)
    assert not [kid for kid in NO_PAYOFF_NEEDED if PAYOFF in roles[kid]]


def test_payoff_only_links_have_both_sides(live):
    for kid in live.payoff_links:
        assert _roles(live.keyword(kid)) == {ENABLER, PAYOFF}, kid


@pytest.mark.parametrize("keyword,name,text,slugs,expected", [
    ("recursion", "Desecrated Tomb", "Whenever one or more creature cards leave your graveyard, create a 1/1 black Bat creature token with flying.", (), {PAYOFF}),
    ("recursion", "Burning Vengeance", "Whenever you cast a spell from your graveyard, Burning Vengeance deals 2 damage to any target.", (), {PAYOFF}),
    ("recursion", "Test Card", "", ("leaves-graveyard-trigger",), {PAYOFF}),
    ("recursion", "Test Card", "Whenever you cast a spell, you may return target card from your graveyard to your hand.", (), {ENABLER}),
    ("spell_copy", "Archmage Emeritus", "Magecraft — Whenever you cast or copy an instant or sorcery spell, draw a card.", (), {PAYOFF}),
    ("spell_copy", "Twincast", "Copy target instant or sorcery spell. You may choose new targets for the copy.", (), {ENABLER}),
    ("spell_copy", "Young Pyromancer", "Whenever you cast an instant or sorcery spell, create a 1/1 red Elemental creature token.", (), set()),
])
def test_recursion_and_spell_copy_roles(live, keyword, name, text, slugs, expected):
    tags = tagging.tag_card(name, "Enchantment", text, set(slugs), live)
    assert {t.role for t in tags if t.keyword == keyword} == expected
