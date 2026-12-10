"""Tests for analysis.synergy on small hand-built decks and the Korvold fixture. No database, no network."""

from __future__ import annotations

import pytest

from analysis import rules, synergy
from analysis.tests.fixture_deck import korvold_deck
from analysis.types import ENABLER, PAYOFF, CardTag, DeckCard


def _rules():
    return rules.load()


def _card(oracle_id: str, name: str, keywords: dict[str, str], board: str = "main",
          type_line: str = "Creature", qty: int = 1) -> DeckCard:
    """A card holding the given keyword -> role map."""
    tags = [CardTag(keyword=k, role=role, source="regex") for k, role in keywords.items()]
    return DeckCard(oracle_id=oracle_id, name=name, qty=qty, board=board, type_line=type_line,
                    cmc=2, color_identity=["B"], tags=tags)


def _oid(cards: list[DeckCard], name: str) -> str:
    return next(c.oracle_id for c in cards if c.name == name)


def test_two_sac_outlets_are_not_linked():
    cards = [_card("o1", "Outlet A", {"sac_outlet": ENABLER}),
             _card("o2", "Outlet B", {"sac_outlet": ENABLER})]
    assert synergy.edges(cards, _rules()) == []


def test_sac_outlet_and_dies_trigger_are_linked_by_one_edge():
    cards = [_card("o1", "Outlet", {"sac_outlet": ENABLER}),
             _card("d1", "Dies", {"dies_trigger": PAYOFF})]
    found = synergy.edges(cards, _rules())
    assert len(found) == 1
    edge = found[0]
    assert (edge.a, edge.b, edge.keyword_a, edge.keyword_b) == ("o1", "d1", "sac_outlet", "dies_trigger")
    edge.model_dump(mode="json")


def test_edges_are_sorted_by_a_b_and_keywords():
    cards = korvold_deck(_rules())
    found = synergy.edges(cards, _rules())
    keys = [(e.a, e.b, e.keyword_a, e.keyword_b) for e in found]
    assert keys == sorted(keys)
    assert found, "the fixture should produce edges"


def test_link_counts_and_scores_for_small_deck():
    cards = [_card("s1", "Sac", {"sac_outlet": ENABLER}),
             _card("d1", "Dies", {"dies_trigger": PAYOFF}),
             _card("r1", "Ramp", {"ramp": ENABLER})]
    found = synergy.edges(cards, _rules())
    counts = synergy.link_counts(cards, found)
    assert counts == {"s1": 1, "d1": 1, "r1": 0}
    assert synergy.scores(counts, cards) == {"s1": 100, "d1": 100, "r1": 0}


def test_scores_are_zero_when_nothing_links():
    cards = [_card("r1", "Ramp", {"ramp": ENABLER})]
    counts = synergy.link_counts(cards, synergy.edges(cards, _rules()))
    assert synergy.scores(counts, cards) == {"r1": 0}


def test_lands_have_no_links_or_score():
    cards = [_card("s1", "Sac", {"sac_outlet": ENABLER}),
             _card("d1", "Dies", {"dies_trigger": PAYOFF}),
             DeckCard(oracle_id="l1", name="Forest", qty=1, board="main", type_line="Basic Land — Forest",
                      cmc=0, tags=[CardTag(keyword="sac_outlet", role=ENABLER, source="regex")])]
    found = synergy.edges(cards, _rules())
    counts = synergy.link_counts(cards, found)
    assert counts["l1"] == 0
    assert synergy.scores(counts, cards)["l1"] == 0


def test_yahenni_has_most_links_and_korvold_is_top_three_on_fixture():
    cards = korvold_deck(_rules())
    found = synergy.edges(cards, _rules())
    counts = synergy.link_counts(cards, found)
    yahenni = _oid(cards, "Yahenni, Undying Partisan")
    korvold = _oid(cards, "Korvold, Fae-Cursed King")
    assert counts[yahenni] == 50
    assert counts[yahenni] == max(counts.values())
    assert counts[korvold] == 47
    top_three = sorted(counts, key=lambda oid: counts[oid], reverse=True)[:3]
    assert korvold in top_three
    assert counts[_oid(cards, "Sol Ring")] == 0


def test_sol_ring_has_no_links_and_zero_score():
    cards = korvold_deck(_rules())
    found = synergy.edges(cards, _rules())
    counts = synergy.link_counts(cards, found)
    scores = synergy.scores(counts, cards)
    sol_ring = _oid(cards, "Sol Ring")
    assert counts[sol_ring] == 0
    assert scores[sol_ring] == 0


def test_keyword_map_lists_every_relation_as_a_pair():
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    found = synergy.edges(cards, rules_obj)
    keyword_map = synergy.keyword_map(cards, found, rules_obj)
    pair_keys = {(p.a, p.b) for p in keyword_map.pairs}
    present = {t.keyword for c in cards if not c.is_land and c.in_deck for t in c.tags}
    # Every relation whose two keywords both appear in the deck is listed (the fixture has no lifegain cards).
    for a, b in rules_obj.relations:
        if a in present and b in present:
            assert (a, b) in pair_keys
    assert len(pair_keys) >= 12
    keyword_map.model_dump(mode="json")


@pytest.mark.parametrize("keyword", ["ramp", "draw", "removal", "tutor"])
def test_support_keywords_are_not_in_rule(keyword):
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    keyword_map = synergy.keyword_map(cards, synergy.edges(cards, rules_obj), rules_obj)
    stat = next(k for k in keyword_map.keywords if k.keyword == keyword)
    assert stat.in_rule is False


def test_keyword_map_counts_and_pair_weight_on_small_deck():
    rules_obj = _rules()
    cards = [_card("s1", "Sac", {"sac_outlet": ENABLER}),
             _card("s2", "Sac Two", {"sac_outlet": ENABLER}),
             _card("d1", "Dies", {"dies_trigger": PAYOFF})]
    keyword_map = synergy.keyword_map(cards, synergy.edges(cards, rules_obj), rules_obj)
    sac = next(k for k in keyword_map.keywords if k.keyword == "sac_outlet")
    assert sac.count == 2
    assert sac.enabler_count == 2
    assert sac.payoff_count == 0
    assert sac.oracle_ids == ["s1", "s2"]  # sorted by name: "Sac" before "Sac Two"
    pair = next(p for p in keyword_map.pairs if (p.a, p.b) == ("sac_outlet", "dies_trigger"))
    assert pair.weight == 2


def test_focus_on_korvold_depth_one():
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    found = synergy.edges(cards, rules_obj)
    korvold = _oid(cards, "Korvold, Fae-Cursed King")
    graph = synergy.focus(cards, found, korvold, depth=1)
    depths = {n.oracle_id: n.depth for n in graph.nodes}
    assert depths[korvold] == 0
    assert all(n.depth in (0, 1) for n in graph.nodes)
    linked = {e.b if e.a == korvold else e.a for e in graph.edges if korvold in (e.a, e.b)}
    assert set(depths) - {korvold} == linked
    assert graph.rank == 2  # only Yahenni has more links
    assert any(g.keyword == "sac_outlet" for g in graph.groups)
    graph.model_dump(mode="json")


def test_focus_on_yahenni_rank_one():
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    found = synergy.edges(cards, rules_obj)
    yahenni = _oid(cards, "Yahenni, Undying Partisan")
    graph = synergy.focus(cards, found, yahenni, depth=1)
    assert graph.rank == 1
    graph.model_dump(mode="json")


def test_focus_depth_two_adds_outer_ring():
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    found = synergy.edges(cards, rules_obj)
    korvold = _oid(cards, "Korvold, Fae-Cursed King")
    depth1 = synergy.focus(cards, found, korvold, depth=1)
    depth2 = synergy.focus(cards, found, korvold, depth=2)
    assert len(depth2.nodes) > len(depth1.nodes)
    assert any(n.depth == 2 for n in depth2.nodes)


def test_focus_raises_key_error_for_maybe_board_and_land():
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    cards.append(_card("maybe1", "Maybe Card", {"sac_outlet": ENABLER}, board="maybe"))
    cards.append(DeckCard(oracle_id="land1", name="Swamp", qty=1, board="main", type_line="Basic Land — Swamp",
                          cmc=0))
    found = synergy.edges(cards, rules_obj)
    with pytest.raises(KeyError):
        synergy.focus(cards, found, "maybe1")
    with pytest.raises(KeyError):
        synergy.focus(cards, found, "land1")


def test_maybe_board_cards_are_ignored_by_edges():
    rules_obj = _rules()
    cards = [_card("s1", "Sac", {"sac_outlet": ENABLER}),
             _card("d1", "Dies", {"dies_trigger": PAYOFF}, board="maybe")]
    assert synergy.edges(cards, rules_obj) == []


def test_deck_qty_is_not_a_link_multiplier():
    rules_obj = _rules()
    cards = [_card("s1", "Sac", {"sac_outlet": ENABLER}, qty=3),
             _card("d1", "Dies", {"dies_trigger": PAYOFF}, qty=2)]
    found = synergy.edges(cards, rules_obj)
    assert len(found) == 1
    assert synergy.link_counts(cards, found) == {"s1": 1, "d1": 1}
