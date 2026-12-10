"""Tests for analysis.themes on the Korvold fixture and a small hand-built deck. No database, no network."""

from __future__ import annotations

from analysis import rules, synergy, themes
from analysis.tests.fixture_deck import korvold_deck
from analysis.types import ENABLER, PAYOFF, CardTag, DeckCard

from mtg_common.analysis_models import Themes


def _rules():
    return rules.load()


def _card(oracle_id: str, name: str, keywords: dict[str, str]) -> DeckCard:
    tags = [CardTag(keyword=k, role=role, source="regex") for k, role in keywords.items()]
    return DeckCard(oracle_id=oracle_id, name=name, qty=1, board="main", type_line="Creature",
                    cmc=2, color_identity=["B"], tags=tags)


def _oid(cards: list[DeckCard], name: str) -> str:
    return next(c.oracle_id for c in cards if c.name == name)


def _fixture_themes() -> tuple[Themes, list[DeckCard]]:
    rules_obj = _rules()
    cards = korvold_deck(rules_obj)
    found = synergy.edges(cards, rules_obj)
    return themes.themes(cards, found, rules_obj), cards


def test_fixture_has_sac_outlet_and_dies_trigger_themes():
    result, _ = _fixture_themes()
    keywords = [t.keyword for t in result.themes]
    assert "sac_outlet" in keywords
    assert "dies_trigger" in keywords


def test_korvold_is_a_bridge_card_in_sac_outlet_theme():
    result, cards = _fixture_themes()
    sac = next(t for t in result.themes if t.keyword == "sac_outlet")
    assert _oid(cards, "Korvold, Fae-Cursed King") in sac.bridge_ids


def test_strengths_are_in_range_and_largest_is_100():
    result, _ = _fixture_themes()
    strengths = [t.strength for t in result.themes]
    assert all(1 <= s <= 100 for s in strengths)
    assert max(strengths) == 100


def test_themes_are_sorted_by_card_count_descending():
    result, _ = _fixture_themes()
    counts = [t.card_count for t in result.themes]
    assert counts == sorted(counts, reverse=True)


def test_support_keywords_are_not_themes():
    result, _ = _fixture_themes()
    keywords = {t.keyword for t in result.themes}
    assert not keywords & {"ramp", "draw", "removal", "tutor"}


def test_outside_count_counts_non_engine_cards():
    result, cards = _fixture_themes()
    rules_obj = _rules()
    engine = {k.id for k in rules_obj.keywords if k.engine}
    expected = sum(1 for c in cards if c.in_deck and not c.is_land and not (c.keywords() & engine))
    assert result.outside_count == expected


def test_gaps_name_partners_with_fewer_than_three_cards():
    result, _ = _fixture_themes()
    for theme in result.themes:
        for gap in theme.gaps:
            assert gap.have < 3
            assert gap.need == 3
            assert gap.keyword != theme.keyword


def test_theme_needs_three_cards():
    rules_obj = _rules()
    cards = [_card("s1", "One", {"sac_outlet": ENABLER}),
             _card("s2", "Two", {"sac_outlet": ENABLER})]
    found = synergy.edges(cards, rules_obj)
    result = themes.themes(cards, found, rules_obj)
    assert result.themes == []
    assert result.outside_count == 0


def test_core_and_bridge_split_on_small_deck():
    rules_obj = _rules()
    cards = [_card("s1", "Core", {"sac_outlet": ENABLER}),
             _card("s2", "Also Core", {"sac_outlet": ENABLER}),
             _card("s3", "Bridge", {"sac_outlet": ENABLER, "dies_trigger": PAYOFF})]
    found = synergy.edges(cards, rules_obj)
    result = themes.themes(cards, found, rules_obj)
    sac = next(t for t in result.themes if t.keyword == "sac_outlet")
    assert sac.core_ids == ["s2", "s1"]  # sorted by name: "Also Core" before "Core"
    assert sac.bridge_ids == ["s3"]
    assert sac.card_count == 3
    result.model_dump(mode="json")
