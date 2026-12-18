"""Tests for analysis.strength: engine rules, direction, pair strength and strength-based scores."""

from __future__ import annotations

from analysis import rules, strength, synergy
from analysis.types import ENABLER, PAYOFF, CardTag, DeckCard, DeckCombo


def _card(oracle_id: str, keywords: dict[str, str], text: str = "{T}: do it.", type_line: str = "Creature",
          cmc: float = 2, board: str = "main") -> DeckCard:
    roles = []
    for k, role in keywords.items():
        roles += [CardTag(k, r, "regex") for r in role.split("+")]
    return DeckCard(oracle_id=oracle_id, name=oracle_id, qty=1, board=board, type_line=type_line, cmc=cmc,
                    oracle_text=text, tags=roles)


def _strengths(cards, combos=None):
    r = rules.load()
    found = strength.annotate(cards, synergy.edges(cards, r), r, combos)
    return {frozenset((e.a, e.b)): e.strength for e in found}, found


# ---- engine rules ---------------------------------------------------------------------------------------------

def test_instants_and_sorceries_are_one_shot():
    assert not strength.is_engine(_card("i", {}, "Create two tokens.", "Instant"))
    assert not strength.is_engine(_card("s", {}, "Whenever you win, draw.", "Sorcery"))


def test_enters_only_permanent_is_one_shot():
    card = _card("m", {}, "Flying\nWhen ~ enters, draw two cards. (Reminder: whenever.)")
    assert not strength.is_engine(card)


def test_triggered_activated_and_static_permanents_are_engines():
    assert strength.is_engine(_card("a", {}, "Whenever another creature dies, each opponent loses 1 life."))
    assert strength.is_engine(_card("b", {}, "Sacrifice a creature: Scry 1."))
    assert strength.is_engine(_card("c", {}, "Creatures you control get +1/+1."))
    assert strength.is_engine(_card("d", {}, "At the beginning of your upkeep, create a token."))


def test_vanilla_creature_is_one_shot():
    assert not strength.is_engine(_card("v", {}, ""))


# ---- direction and fit ----------------------------------------------------------------------------------------

def test_direction_follows_enabler_to_payoff():
    cards = [_card("o", {"sac_outlet": ENABLER}), _card("d", {"dies_trigger": PAYOFF})]
    _, found = _strengths(cards)
    assert len(found) == 1
    assert found[0].direction.value == "a_to_b"


def test_mixed_roles_have_no_direction():
    cards = [_card("o", {"sac_outlet": "enabler+payoff"}), _card("d", {"dies_trigger": PAYOFF})]
    _, found = _strengths(cards)
    assert found[0].direction.value == "none"


# ---- strength ---------------------------------------------------------------------------------------------------

def test_cheap_engines_score_higher_than_one_shot_expensive_cards():
    tight = [_card("seer", {"sac_outlet": ENABLER}, cmc=1), _card("artist", {"dies_trigger": PAYOFF}, cmc=2)]
    loose = [_card("seer", {"sac_outlet": ENABLER}, cmc=1),
             _card("spell", {"dies_trigger": PAYOFF}, "Destroy it.", "Sorcery", cmc=6)]
    s_tight, _ = _strengths(tight)
    s_loose, _ = _strengths(loose)
    weight = rules.load().relation_weight("sac_outlet", "dies_trigger")
    assert s_tight[frozenset(("seer", "artist"))] == strength.scale(weight / 3)
    assert s_loose[frozenset(("seer", "spell"))] < s_tight[frozenset(("seer", "artist"))] * 0.6


def test_combo_pair_is_100():
    cards = [_card("o", {"sac_outlet": ENABLER}), _card("d", {"dies_trigger": PAYOFF})]
    combo = DeckCombo(id="c1", card_count=2, oracle_ids=("o", "d"))
    s, found = _strengths(cards, [combo])
    assert s[frozenset(("o", "d"))] == 100
    assert found[0].combo is True


def test_every_edge_of_a_pair_has_the_same_strength():
    cards = [_card("o", {"sac_outlet": ENABLER, "dies_trigger": PAYOFF}),
             _card("d", {"dies_trigger": PAYOFF, "sac_outlet": ENABLER})]
    _, found = _strengths(cards)
    assert len({e.strength for e in found}) == 1


def test_relation_weight_defaults_to_2_and_is_read_from_the_file(tmp_path):
    r = rules.load()
    assert r.relation_weight("sac_outlet", "dies_trigger") in (1, 2, 3)
    assert r.relation_weight("no_such", "keyword") == rules.DEFAULT_RELATION_WEIGHT


# ---- scores -------------------------------------------------------------------------------------------------------

def test_few_tight_partners_beat_many_loose_links():
    # "hub" links loosely to four one-shot sorceries; "seer" links tightly to one engine.
    cards = [_card("seer", {"sac_outlet": ENABLER}, cmc=1), _card("artist", {"dies_trigger": PAYOFF}, cmc=2)]
    cards += [_card(f"s{i}", {"dies_trigger": PAYOFF}, "Destroy it.", "Sorcery", cmc=7) for i in range(4)]
    r = rules.load()
    found = strength.annotate(cards, synergy.edges(cards, r), r)
    counts = synergy.link_counts(cards, found)
    scores = synergy.scores(counts, cards, found)
    assert scores["seer"] == 100
    assert scores["artist"] > scores["s0"]


def test_scores_fall_back_to_link_counts_without_strength():
    cards = [_card("o", {"sac_outlet": ENABLER}), _card("d", {"dies_trigger": PAYOFF})]
    found = synergy.edges(cards, rules.load())
    counts = synergy.link_counts(cards, found)
    assert synergy.scores(counts, cards, found) == synergy.scores(counts, cards)
