"""Tests for analysis.ai_tags: the merge rules, reading the AI results, and an end-to-end analyse.

The database tests run against the database in TEST_DATABASE_URL (scripts/test-all.sh builds one with scripts/test-db.sh).
"""

from __future__ import annotations

import hashlib

import pytest
from psycopg.types.json import Jsonb

from analysis import ai_tags, service, tagging
from analysis import rules as rules_module
from analysis.types import ENABLER, PAYOFF, CardTag
from mtg_common import db as mtg_db
from mtg_common.analysis_models import AnalyseRequest

VALID = ["ramp", "draw", "sac_outlet"]   # rules order for the pure tests


# ---------- merge (pure) ----------

def test_no_ai_result_leaves_baseline_unchanged():
    baseline = [CardTag("ramp", ENABLER, "regex")]
    tags, reasons = ai_tags.merge(baseline, None, VALID)
    assert tags == baseline
    assert reasons == {}


def test_remove_drops_both_roles():
    baseline = [CardTag("ramp", ENABLER, "regex"), CardTag("ramp", PAYOFF, "regex"),
                CardTag("draw", ENABLER, "regex")]
    tags, reasons = ai_tags.merge(baseline, {"remove": ["ramp"]}, VALID)
    assert tags == [CardTag("draw", ENABLER, "regex")]
    assert reasons == {}


def test_remove_never_drops_an_oracle_tag():
    baseline = [CardTag("ramp", ENABLER, "oracle_tag"), CardTag("ramp", PAYOFF, "regex")]
    tags, _ = ai_tags.merge(baseline, {"remove": ["ramp"]}, VALID)
    assert tags == [CardTag("ramp", ENABLER, "oracle_tag")]


def test_add_appends_ai_tag_with_its_reason():
    baseline = [CardTag("ramp", ENABLER, "regex")]
    ai = {"add": [{"keyword": "draw", "role": ENABLER, "reason": "Draws a card on the ETB"}]}
    tags, reasons = ai_tags.merge(baseline, ai, VALID)
    assert CardTag("draw", ENABLER, "ai") in tags
    assert reasons == {("draw", ENABLER): "Draws a card on the ETB"}


def test_add_for_unknown_keyword_is_ignored():
    tags, reasons = ai_tags.merge([], {"add": [{"keyword": "not_a_keyword", "role": ENABLER,
                                                   "reason": "x"}]}, VALID)
    assert tags == []
    assert reasons == {}


def test_add_duplicating_a_baseline_tag_is_ignored():
    baseline = [CardTag("ramp", ENABLER, "regex")]
    ai = {"add": [{"keyword": "ramp", "role": ENABLER, "reason": "again"}]}
    tags, reasons = ai_tags.merge(baseline, ai, VALID)
    assert tags == baseline
    assert reasons == {}


def test_order_follows_rules_then_enabler_before_payoff():
    baseline = [CardTag("ramp", ENABLER, "regex")]
    ai = {"add": [
        {"keyword": "draw", "role": ENABLER, "reason": "a"},
        {"keyword": "ramp", "role": PAYOFF, "reason": "b"},
    ]}
    tags, _ = ai_tags.merge(baseline, ai, VALID)
    assert [(t.keyword, t.role) for t in tags] == [("ramp", ENABLER), ("ramp", PAYOFF), ("draw", ENABLER)]


def test_current_prompt_version_reads_rules():
    assert ai_tags.current_prompt_version(rules_module.rules_dir()) == "card-v2"


# ---------- database ----------

@pytest.fixture(scope="module")
def rules():
    return rules_module.load()


@pytest.fixture(scope="module")
def weights():
    return rules_module.load_power_weights()


@pytest.fixture(scope="module")
def conn(rules):
    c = mtg_db.connect(mtg_db.test_database_url(), retries=5, autocommit=True)
    service.ensure_tags(c, rules)
    yield c
    c.close()


@pytest.fixture
def sol_ring(conn):
    """Sol Ring's oracle id and text. Its AI rows are removed after each test."""
    oracle_id, text = conn.execute(
        "SELECT oracle_id, oracle_text FROM card.cards WHERE name = 'Sol Ring'"
    ).fetchone()
    yield oracle_id, text
    conn.execute("DELETE FROM llm.card_llm_tags WHERE oracle_id = %s", (oracle_id,))


def text_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()


def insert_ai_row(conn, oracle_id, prompt_version, oracle_text_hash, result):
    conn.execute(
        """
        INSERT INTO llm.card_llm_tags (oracle_id, prompt_version, oracle_text_hash, model, confidence, result)
        VALUES (%s, %s, %s, 'test-model', 'high', %s)
        ON CONFLICT (oracle_id, prompt_version) DO UPDATE SET
          oracle_text_hash = EXCLUDED.oracle_text_hash, result = EXCLUDED.result
        """,
        (oracle_id, prompt_version, oracle_text_hash, Jsonb(result)),
    )


def ai_result(oracle_id, remove=(), add=()):
    return {
        "oracle_id": oracle_id,
        "model": "test-model",
        "prompt_version": "card-v2",
        "confirm": [],
        "remove": list(remove),
        "add": list(add),
        "confidence": "high",
        "created_at": "2026-12-10T00:00:00Z",
    }


def test_load_ai_results_returns_matching_hash(conn, sol_ring):
    oracle_id, text = sol_ring
    result = ai_result(oracle_id, remove=["ramp"])
    insert_ai_row(conn, oracle_id, "card-v2", text_hash(text), result)
    loaded = ai_tags.load_ai_results(conn, [(oracle_id, text)], "card-v2")
    assert loaded == {oracle_id: result}


def test_load_ai_results_ignores_wrong_hash(conn, sol_ring):
    oracle_id, text = sol_ring
    insert_ai_row(conn, oracle_id, "card-v2", text_hash("an older oracle text"), ai_result(oracle_id))
    assert ai_tags.load_ai_results(conn, [(oracle_id, text)], "card-v2") == {}


def test_load_ai_results_ignores_other_prompt_version(conn, sol_ring):
    oracle_id, text = sol_ring
    insert_ai_row(conn, oracle_id, "card-v0", text_hash(text), ai_result(oracle_id))
    assert ai_tags.load_ai_results(conn, [(oracle_id, text)], "card-v2") == {}


def test_load_ai_results_database_error_gives_empty_result(rules):
    closed = mtg_db.connect(mtg_db.test_database_url(), retries=5, autocommit=True)
    closed.close()
    assert ai_tags.load_ai_results(closed, [("any-id", "text")], "card-v2") == {}


def test_analyse_uses_ai_tags_for_sol_ring(conn, rules, weights, sol_ring):
    oracle_id, text = sol_ring
    # Sol Ring's ramp tag comes from an Oracle Tag, so the AI's removal of it is ignored.
    assert any(t.keyword == "ramp" for t in tagging.tags_for(conn, [oracle_id], rules)[oracle_id])
    insert_ai_row(conn, oracle_id, "card-v2", text_hash(text), ai_result(
        oracle_id,
        remove=["ramp"],
        add=[{"keyword": "draw", "role": ENABLER, "reason": "Test reason for the draw tag"}],
    ))
    request = AnalyseRequest(
        deck_version_id=301,
        cards=[{"oracle_id": oracle_id, "qty": 1, "board": "main"}],
        intent={},
        settings={"extra_turn_threshold": 2},
    )

    result = service.analyse(conn, request, rules, weights)

    (card,) = [c for c in result.cards if c.oracle_id == oracle_id]
    draw = [t for t in card.tags if t.keyword == "draw"]
    assert len(draw) == 1
    assert draw[0].source.value == "ai"
    assert draw[0].reason
    assert [t.source.value for t in card.tags if t.keyword == "ramp"] == ["oracle_tag"]


def test_a_late_ai_answer_makes_the_stored_result_out_of_date(conn, rules, weights, sol_ring):
    oracle_id, oracle_text = sol_ring
    request = AnalyseRequest.model_validate({
        "deck_version_id": 930, "cards": [{"oracle_id": oracle_id, "qty": 1, "board": "main"}],
        "intent": {}, "settings": {"extra_turn_threshold": 2},
    })
    service.analyse(conn, request, rules, weights)
    assert service.get_analysis(conn, 930) is not None

    conn.execute(
        "INSERT INTO llm.card_llm_tags (oracle_id, prompt_version, oracle_text_hash, model, confidence, result) "
        "VALUES (%s, %s, %s, 'test', 'high', %s)",
        (oracle_id, ai_tags.current_prompt_version(rules_module.rules_dir()),
         ai_tags.oracle_text_hash(oracle_text), Jsonb({})),
    )
    conn.commit()

    assert service.get_analysis(conn, 930) is None
    service.analyse(conn, request, rules, weights)
    assert service.get_analysis(conn, 930) is not None


def test_added_pairs_keeps_keywords_the_rules_do_not_have():
    ai = ai_result("x", add=[
        {"keyword": "ai_new", "role": PAYOFF, "reason": "A reason."},
        {"keyword": "draw", "role": "bogus", "reason": "A reason."},
    ])
    assert ai_tags.added_pairs(ai) == [("ai_new", PAYOFF)]
    assert ai_tags.added_pairs(None) == []


def test_a_forced_recheck_that_replaces_an_answer_makes_the_stored_result_out_of_date(conn, rules, weights, sol_ring):
    oracle_id, oracle_text = sol_ring
    prompt = ai_tags.current_prompt_version(rules_module.rules_dir())
    insert_ai_row(conn, oracle_id, prompt, text_hash(oracle_text), ai_result(
        oracle_id, add=[{"keyword": "draw", "role": ENABLER, "reason": "First reason."}]))
    request = AnalyseRequest.model_validate({
        "deck_version_id": 931, "cards": [{"oracle_id": oracle_id, "qty": 1, "board": "main"}],
        "intent": {}, "settings": {"extra_turn_threshold": 2},
    })
    service.analyse(conn, request, rules, weights)
    assert service.get_analysis(conn, 931) is not None

    # What the card pass does when a forced re-check saves an answer: the same row, replaced and saved again.
    conn.execute(
        "UPDATE llm.card_llm_tags SET result = %s, created_at = now() WHERE oracle_id = %s AND prompt_version = %s",
        (Jsonb(ai_result(oracle_id, add=[{"keyword": "draw", "role": ENABLER, "reason": "Second reason."}])),
         oracle_id, prompt),
    )

    assert service.get_analysis(conn, 931) is None
    service.analyse(conn, request, rules, weights)
    fresh = service.get_analysis(conn, 931)
    assert fresh is not None
    (card,) = [c for c in fresh.cards if c.oracle_id == oracle_id]
    assert [t.reason for t in card.tags if t.keyword == "draw"] == ["Second reason."]
