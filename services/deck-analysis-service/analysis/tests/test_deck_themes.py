"""Deck themes: points per card by role, and shares that add up to 100."""

from __future__ import annotations

import os
from pathlib import Path

from analysis import rules
from analysis.deck_themes import deck_themes
from analysis.tests.test_strength import _card
from analysis.types import ENABLER, PAYOFF, CardTag

CONFIG = {
    "points": {"payoff": 3, "enabler": 2, "type": 1},
    "self_payoff_share": 0.25,
    "commander_multiplier": 2,
    "themes": [{"name": "Artifacts", "keywords": ["artifacts", "artifact_payoff"]},
               {"name": "Lifegain", "keywords": ["lifegain"]},
               {"name": "Mill", "keywords": ["mill_opponents"]}],
}


def _rows(cards):
    return [(t["name"], t["percent"], t["points"], t["card_count"]) for t in deck_themes(cards, CONFIG)]


def test_a_card_that_pays_itself_off_counts_the_other_role_at_a_quarter():
    both = _card("a", {"artifacts": ENABLER, "artifact_payoff": PAYOFF, "lifegain": ENABLER})
    assert _rows([both]) == [("Artifacts", 64, 3.5, 1), ("Lifegain", 36, 2, 1)]


def test_the_commander_doubles_its_points_for_each_theme():
    commander = _card("cmd", {"artifacts": PAYOFF}, board="commander")
    main = _card("a", {"lifegain": ENABLER})
    # Without the multiplier Artifacts would have 3 of 5 points (60%); the commander's 3 counts as 6.
    assert _rows([commander, main]) == [("Artifacts", 75, 6, 1), ("Lifegain", 25, 2, 1)]


def test_a_card_type_alone_scores_least():
    card = _card("a", {})
    card.tags = [CardTag(keyword="artifacts", role=ENABLER, source="type")]
    assert _rows([card]) == [("Artifacts", 100, 1, 1)]


def test_rounded_shares_still_add_up_to_100():
    cards = [_card(i, {k: ENABLER}) for i, k in (("a", "artifacts"), ("b", "lifegain"), ("c", "mill_opponents"))]
    assert [r[1] for r in _rows(cards)] == [34, 33, 33]


def test_lands_maybeboard_and_unlisted_keywords_add_nothing():
    cards = [_card("l", {"lifegain": ENABLER}, type_line="Land"),
             _card("m", {"lifegain": ENABLER}, board="maybe"),
             _card("r", {"ramp": ENABLER})]
    assert deck_themes(cards, CONFIG) == []


def test_the_shipped_mapping_names_real_keywords():
    live = rules.load(Path(os.environ["LIVE_RULES_DIR"]) / "keywords.yaml")
    mapped = [k for t in rules.load_theme_rules()["themes"] for k in t["keywords"]]
    assert len(mapped) == len(set(mapped))
    assert set(mapped) <= set(live.keyword_ids())
