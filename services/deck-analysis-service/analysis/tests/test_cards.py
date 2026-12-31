"""Tests for analysis.cards.load_deck_cards against the database in TEST_DATABASE_URL."""

from __future__ import annotations

import pytest

from analysis import rules as rules_module
from analysis import tagging
from analysis.cards import UnknownCardError, load_deck_cards
from mtg_common import db as mtg_db


@pytest.fixture(scope="module")
def rules():
    return rules_module.load()


@pytest.fixture(scope="module")
def conn(rules):
    c = mtg_db.connect(mtg_db.test_database_url(), retries=5, autocommit=True)
    tagging.rebuild(c, rules)
    yield c
    c.close()


def oracle_id(conn, name: str) -> str:
    row = conn.execute("SELECT oracle_id FROM card.cards WHERE name = %s", (name,)).fetchone()
    assert row is not None, f"{name} is not in the test database"
    return row[0]


def test_load_deck_cards(conn, rules):
    korvold = oracle_id(conn, "Korvold, Fae-Cursed King")
    sol_ring = oracle_id(conn, "Sol Ring")
    witch = oracle_id(conn, "Witch's Oven")
    inputs = [(korvold, 1, "commander"), (sol_ring, 1, "main"), (witch, 1, "maybe")]

    cards = load_deck_cards(conn, inputs, rules)

    assert [c.oracle_id for c in cards] == [korvold, sol_ring, witch]
    assert [c.board for c in cards] == ["commander", "main", "maybe"]
    assert [c.name for c in cards] == ["Korvold, Fae-Cursed King", "Sol Ring", "Witch's Oven"]

    # Tags come from the stored mechanics.
    korvold_keywords = {t.keyword for t in cards[0].tags}
    assert {"sac_outlet", "sac_trigger", "draw"} <= korvold_keywords
    assert "ramp" in {t.keyword for t in cards[1].tags}
    assert {"sac_outlet", "makes_tokens", "food"} <= {t.keyword for t in cards[2].tags}

    # game_changer and legal_commander match the database row.
    for card in cards:
        row = conn.execute(
            "SELECT game_changer, legal_commander, mana_cost, cmc FROM card.cards WHERE oracle_id = %s",
            (card.oracle_id,),
        ).fetchone()
        assert card.game_changer is bool(row[0])
        assert card.legal_commander is bool(row[1])
        assert card.mana_cost == (row[2] or "")
        assert card.cmc == float(row[3] or 0.0)
        assert card.is_land is False


def test_null_mana_cost_becomes_empty_string(conn, rules):
    """Lands have no mana cost; the DeckCard field is "" rather than None."""
    bog = oracle_id(conn, "Bojuka Bog")
    (card,) = load_deck_cards(conn, [(bog, 1, "main")], rules)
    assert card.mana_cost == ""
    assert card.is_land is True


def test_unknown_card_raises(conn, rules):
    known = oracle_id(conn, "Sol Ring")
    unknown = "00000000-0000-0000-0000-000000000000"
    with pytest.raises(UnknownCardError) as err:
        load_deck_cards(conn, [(known, 1, "main"), (unknown, 1, "main")], rules)
    assert err.value.missing_ids == [unknown]
