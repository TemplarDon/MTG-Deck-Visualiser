"""Tests for analysis.service against the mtg_test_analysis database (built by scripts/test-db.sh)."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest

from analysis import rules as _rules_mod

RULES_FOR_COUNT = _rules_mod.load()

from analysis import rules as rules_module
from analysis import service, tagging
from mtg_common import db as mtg_db
from mtg_common.analysis_models import AnalyseRequest, DeckAnalysis

# In Compose the fixtures are mounted at /app/fixtures (see docker-compose.yml).
FIXTURES = Path("/app/fixtures")
KORVOLD_DECK = FIXTURES / "archidekt" / "deck-public.json"


@pytest.fixture(scope="module")
def rules():
    return rules_module.load()


@pytest.fixture(scope="module")
def weights():
    return rules_module.load_power_weights()


@pytest.fixture(scope="module")
def conn():
    c = mtg_db.connect(mtg_db.test_database_url(), retries=5)
    yield c
    c.rollback()
    c.close()


@pytest.fixture(scope="module")
def built(conn, rules):
    """Baseline tags are built once for the module, as the app does on startup."""
    service.ensure_tags(conn, rules)
    return True


def oracle_id(conn, name: str) -> str:
    row = conn.execute("SELECT oracle_id FROM card.cards WHERE name = %s", (name,)).fetchone()
    assert row is not None, f"{name} is not in the test database"
    return row[0]


def korvold_request(deck_version_id: int = 1) -> AnalyseRequest:
    """The Korvold deck from the Archidekt fixture, as the caller would send it."""
    deck = json.loads(KORVOLD_DECK.read_text(encoding="utf-8"))
    cards = []
    for entry in deck["cards"]:
        board = "commander" if "Commander" in entry["categories"] else "main"
        cards.append({
            "oracle_id": entry["card"]["oracleCard"]["uid"],
            "qty": entry["quantity"],
            "board": board,
        })
    return AnalyseRequest(
        deck_version_id=deck_version_id,
        cards=cards,
        intent={},
        settings={"extra_turn_threshold": 2},
    )


def test_analyse_korvold_sample(conn, rules, weights, built):
    request = korvold_request(deck_version_id=101)
    started = time.perf_counter()
    result = service.analyse(conn, request, rules, weights)
    elapsed = time.perf_counter() - started

    assert DeckAnalysis.model_validate(result.model_dump(mode="json")) == result
    assert result.stats.total_cards == 100
    commander = [c for c in result.cards if c.board.value == "commander"]
    assert len(commander) == 1
    assert commander[0].group.value == "Commander"
    # One KeywordDef per keyword in the rules file (the placeholder list grows over time).
    assert len([k for k in result.keywords if not k.id.startswith("typal_")]) == len(RULES_FOR_COUNT.keywords)
    assert elapsed < 1.0, f"analyse took {elapsed:.2f}s"

    row = conn.execute(
        "SELECT count(*) FROM analysis.deck_analysis WHERE deck_version_id = %s", (101,)
    ).fetchone()
    assert row[0] == 1


def test_analyse_replaces_stored_result(conn, rules, weights, built):
    service.analyse(conn, korvold_request(deck_version_id=102), rules, weights)
    service.analyse(conn, korvold_request(deck_version_id=102), rules, weights)
    row = conn.execute(
        "SELECT count(*) FROM analysis.deck_analysis WHERE deck_version_id = %s", (102,)
    ).fetchone()
    assert row[0] == 1
    stored = service.get_analysis(conn, 102)
    assert stored is not None and stored.deck_version_id == 102


def test_get_analysis_unknown_is_none(conn, built):
    assert service.get_analysis(conn, 999_999_999) is None


def test_data_version(conn):
    version = service.data_version(conn)
    assert len(version) == 12
    int(version, 16)  # raises if not hex

    class _RollBack(Exception):
        """Raised inside the transaction so it is rolled back and the data_versions rows come back."""

    try:
        with conn.transaction():
            conn.execute("DELETE FROM card.data_versions")
            assert service.data_version(conn) == "none"
            raise _RollBack
    except _RollBack:
        pass

    assert service.data_version(conn) == version


def test_matched_combos(conn):
    cauldron = oracle_id(conn, "Cauldron Familiar")
    ovens = oracle_id(conn, "Witch's Oven")
    mayhem = oracle_id(conn, "Mayhem Devil")

    two = service.matched_combos(conn, [cauldron, ovens])
    assert [c.id for c in two] == ["fixture-1"]

    three = service.matched_combos(conn, [cauldron, ovens, mayhem])
    assert [c.id for c in three] == ["fixture-1", "fixture-3"]


def test_maybe_board_copy_of_a_deck_card_has_no_links_or_score():
    from analysis.types import DeckCard

    for board, expected in (("main", (3, 80)), ("maybe", (0, 0))):
        card = DeckCard(oracle_id="x", name="X", qty=1, board=board, type_line="Instant", cmc=1.0,
                        mana_cost="{R}", color_identity=["R"], game_changer=False, tags=[])
        result = service.analysed_card(card, {"x": 3}, {"x": 80}, {})
        assert (result.links, result.score) == expected


def test_enabling_or_switching_off_an_ai_keyword_makes_the_stored_result_out_of_date(conn, rules, weights, built):
    request = korvold_request(deck_version_id=950)
    service.analyse(conn, request, rules, weights)
    assert service.get_analysis(conn, 950) is not None
    try:
        conn.execute(
            "INSERT INTO llm.ai_keywords (id, name, definition, enabler_description, payoff_description, model, "
            "source_decklist) VALUES ('ai_test_stale', 'Stale', 'd', 'e', 'p', 'test-model', 'test')"
        )
        conn.commit()
        assert service.get_analysis(conn, 950) is None

        service.analyse(conn, request, rules, weights)
        assert service.get_analysis(conn, 950) is not None

        conn.execute("UPDATE llm.ai_keywords SET enabled = false WHERE id = 'ai_test_stale'")
        conn.commit()
        assert service.get_analysis(conn, 950) is None
    finally:
        conn.execute("DELETE FROM llm.ai_keywords WHERE id = 'ai_test_stale'")
        conn.commit()
