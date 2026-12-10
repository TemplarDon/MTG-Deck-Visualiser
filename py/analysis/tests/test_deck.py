"""Tests for analysis.deck on the Korvold fixture. No database, no network."""

from __future__ import annotations

import dataclasses

from analysis import deck, rules
from analysis.tests.fixture_deck import korvold_deck
from analysis.types import DeckCard

from mtg_common.analysis_models import DeckStats, HealthCheck, Status2


def _rules():
    return rules.load()


def _card(**overrides) -> DeckCard:
    base = dict(oracle_id="x", name="Card", qty=1, board="main", type_line="Creature",
                cmc=2, color_identity=["B"])
    base.update(overrides)
    return DeckCard(**base)


def _check(checks: list[HealthCheck], check_id: str) -> HealthCheck:
    return next(c for c in checks if c.id == check_id)


def test_stats_on_fixture():
    cards = korvold_deck(_rules())
    s = deck.stats(cards)
    assert isinstance(s, DeckStats)
    assert s.total_cards == 100
    assert s.lands == 34
    assert s.nonlands == 66
    assert len(s.curve) == 8
    assert [p.mv for p in s.curve] == list(range(8))
    assert s.color_identity == ["B", "R", "G"]
    s.model_dump(mode="json")


def test_pips_for_mixed_cost():
    cost_card = _card(mana_cost="{2}{B}{B/G}{W/P}")
    pips = deck.stats([cost_card]).pips
    assert (pips.B, pips.G, pips.W) == (2, 1, 1)
    assert (pips.U, pips.R, pips.C) == (0, 0, 0)


def test_pips_count_both_faces_and_ignore_numbers():
    split = _card(mana_cost="{1}{W} // {2}{C}{X}", qty=2)
    pips = deck.stats([split]).pips
    assert (pips.W, pips.C) == (2, 2)


def test_card_group():
    assert deck.card_group(_card(type_line="Artifact Creature — Golem")) == "Creature"
    land = _card(type_line="Land Creature — Forest Dryad")
    assert land.is_land
    assert deck.card_group(land) == "Land"
    cards = korvold_deck(_rules())
    commander = next(c for c in cards if c.board == "commander")
    assert deck.card_group(commander) == "Commander"


def test_health_fixture_passes_card_count():
    cards = korvold_deck(_rules())
    checks = deck.health(cards, deck.stats(cards))
    assert [c.id for c in checks] == [
        "card_count", "land_count", "color_identity", "ramp", "draw", "removal", "legality",
    ]
    assert _check(checks, "card_count").status == Status2.pass_
    assert _check(checks, "land_count").status == Status2.pass_
    assert _check(checks, "color_identity").status == Status2.pass_
    assert _check(checks, "legality").status == Status2.pass_
    for check in checks:
        check.model_dump(mode="json")


def test_removing_one_card_fails_card_count():
    cards = korvold_deck(_rules())
    swamps = [c for c in cards if c.name == "Swamp"]
    trimmed = [c for c in cards if c.name != "Swamp"]
    trimmed.append(dataclasses.replace(swamps[0], qty=33))
    checks = deck.health(trimmed, deck.stats(trimmed))
    check = _check(checks, "card_count")
    assert check.status == Status2.fail
    assert "99" in check.message


def test_blue_card_fails_colour_identity():
    cards = korvold_deck(_rules())
    blue = _card(oracle_id="oid-blue", name="Blue Thing", color_identity=["U"])
    cards.append(blue)
    checks = deck.health(cards, deck.stats(cards))
    check = _check(checks, "color_identity")
    assert check.status == Status2.fail
    assert "Blue Thing" in check.message
    assert check.oracle_ids == ["oid-blue"]


def test_no_commander_warns_on_colour_identity():
    cards = [dataclasses.replace(c, board="main") if c.board == "commander" else c
             for c in korvold_deck(_rules())]
    checks = deck.health(cards, deck.stats(cards))
    assert _check(checks, "color_identity").status == Status2.warn


def test_illegal_card_fails_legality():
    cards = korvold_deck(_rules())
    cards.append(_card(oracle_id="oid-ban", name="Banned Card", legal_commander=False))
    checks = deck.health(cards, deck.stats(cards))
    check = _check(checks, "legality")
    assert check.status == Status2.fail
    assert check.oracle_ids == ["oid-ban"]


def test_ramp_draw_removal_counts_on_fixture():
    cards = korvold_deck(_rules())
    checks = deck.health(cards, deck.stats(cards))
    ramp = _check(checks, "ramp")
    assert ramp.status == Status2.pass_
    assert len(ramp.oracle_ids) == 14  # non-land cards tagged Ramp in the mockup
    assert _check(checks, "removal").status == Status2.pass_
    assert _check(checks, "draw").status == Status2.pass_


def test_low_land_count_warns():
    cards = korvold_deck(_rules())
    cards = [dataclasses.replace(c, qty=30) if c.name == "Swamp" else c for c in cards]
    s = deck.stats(cards)
    check = _check(deck.health(cards, s), "land_count")
    assert check.status == Status2.warn
    assert "low" in check.message
