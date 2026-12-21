"""Tests for analysis.ai_keywords: the per-deck rules from llm.ai_keywords, and the database reads.

The database tests run against the mtg_test_analysis database (built by scripts/test-db.sh, which needs
migration 00015 in the migrate image). Their rows use ids starting with ai_test_ and are removed after each test.
"""

from __future__ import annotations

import pytest
from psycopg.types.json import Jsonb

from analysis import ai_keywords, ai_tags, cards as cards_module, rules as rules_module, service, synergy
from analysis.ai_keywords import AIKeyword
from analysis.tests.test_service import korvold_request
from analysis.tests.test_strength import _card
from analysis.types import ENABLER, PAYOFF, CardTag
from mtg_common import db as mtg_db


@pytest.fixture(scope="module")
def rules():
    return rules_module.load()


def _row(**fields) -> AIKeyword:
    base = dict(id="ai_lifegain", name="Lifegain", definition="Cards that gain life.",
                enabler_description="Gains life.", payoff_description="Rewards life gain.")
    base.update(fields)
    return AIKeyword(**base)


def _tags(card):
    return {(t.keyword, t.role, t.source) for t in card.tags if t.keyword.startswith("ai_")}


# ---------- apply (pure) ----------

def test_a_payoff_and_a_different_enabler_make_the_keyword(rules):
    payoff = _card("pay", {}, "Whenever you GAIN LIFE, draw a card.")
    enabler = _card("en", {}, "Gain 3 life.")
    row = _row(payoff_patterns=[r"whenever you gain life"], enabler_patterns=[r"gain \d+ life"])

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [row])

    kw = extended.keyword("ai_lifegain")
    assert (kw.engine, kw.group, kw.ai_generated, kw.abbr) == (True, "AI-made", True, "Li")
    assert kw.enabler_description == "Gains life." and kw.payoff_description == "Rewards life gain."
    assert _tags(payoff) == {("ai_lifegain", PAYOFF, "ai")}
    assert _tags(enabler) == {("ai_lifegain", ENABLER, "ai")}
    assert themes == [{"name": "Lifegain", "keywords": ["ai_lifegain"]}]


def test_one_card_cannot_pay_itself_off(rules):
    solo = _card("solo", {}, "Whenever you gain life, gain 3 life.")
    row = _row(payoff_patterns=[r"whenever you gain life"], enabler_patterns=[r"gain \d+ life"])

    extended, themes = ai_keywords.apply([solo], rules, [row])

    assert extended is rules and themes == []
    assert _tags(solo) == set()


def test_listed_oracle_ids_count_and_a_bad_pattern_is_skipped(rules):
    payoff = _card("pay", {}, "Whenever you gain life, draw.")
    listed = _card("listed", {}, "A card with no matching text.")
    row = _row(
        enabler_patterns=["(unclosed", r"gain \d+ life"],
        cards=[{"oracle_id": "listed", "role": ENABLER}, {"oracle_id": "pay", "role": "other"}],
        payoff_patterns=[r"whenever you gain life"],
    )

    extended, _ = ai_keywords.apply([payoff, listed], rules, [row])

    assert "ai_lifegain" in extended.keyword_ids()
    assert _tags(listed) == {("ai_lifegain", ENABLER, "ai")}
    assert _tags(payoff) == {("ai_lifegain", PAYOFF, "ai")}


def test_a_maybe_board_card_does_not_count(rules):
    payoff = _card("pay", {}, "Whenever you gain life, draw.", board="maybe")
    enabler = _card("en", {}, "Gain 3 life.")
    row = _row(payoff_patterns=[r"whenever you gain life"], enabler_patterns=[r"gain \d+ life"])

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [row])

    assert extended is rules and themes == []


def test_relations_to_the_keyword_itself_and_to_known_keywords(rules):
    payoff = _card("pay", {}, "Whenever you gain life, draw.")
    enabler = _card("en", {}, "Gain 3 life.")
    row = _row(
        payoff_patterns=[r"whenever you gain life"], enabler_patterns=[r"gain \d+ life"],
        relations=[{"keyword": "draw", "weight": 3}, {"keyword": "ai_missing", "weight": 2},
                   {"keyword": "ramp", "weight": 5}],
    )

    extended, _ = ai_keywords.apply([payoff, enabler], rules, [row])

    assert "ai_lifegain" in extended.payoff_links
    assert extended.relation_weight("ai_lifegain", "ai_lifegain") == 2
    assert extended.relation_weight("ai_lifegain", "draw") == 3
    assert extended.related("ai_lifegain", "draw")
    assert not extended.related("ai_lifegain", "ramp")
    assert not extended.related("ai_lifegain", "ai_missing")
    # The new keyword links a payoff to an enabler only, through the payoff_links rule.
    pairs = {frozenset((e.a, e.b)) for e in synergy.edges([payoff, enabler], extended) if e.keyword_a == "ai_lifegain"}
    assert pairs == {frozenset(("pay", "en"))}


def test_oracle_tags_give_the_role_to_the_cards_that_carry_them(rules):
    payoff = _card("pay", {}, "Draw a card.")
    enabler = _card("en", {}, "Make a token.")
    payoff.oracle_tags = {"fake-payoff-tag"}
    enabler.oracle_tags = {"fake-enabler-tag", "unrelated-tag"}
    row = _row(enabler_oracle_tags=["fake-enabler-tag"], payoff_oracle_tags=["fake-payoff-tag"])

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [row])

    assert extended is not rules
    assert _tags(payoff) == {("ai_lifegain", PAYOFF, "ai")}
    assert _tags(enabler) == {("ai_lifegain", ENABLER, "ai")}
    assert themes == [{"name": "Lifegain", "keywords": ["ai_lifegain"]}]


def test_an_oracle_tag_that_no_deck_card_holds_makes_no_keyword(rules):
    payoff = _card("pay", {}, "Draw a card.")
    enabler = _card("en", {}, "Make a token.")
    payoff.oracle_tags = {"fake-payoff-tag"}
    row = _row(enabler_oracle_tags=["fake-enabler-tag"], payoff_oracle_tags=["fake-payoff-tag"])

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [row])

    assert extended is rules and themes == []
    assert _tags(payoff) == set() and _tags(enabler) == set()


def test_a_maybe_board_card_with_an_oracle_tag_does_not_count(rules):
    payoff = _card("pay", {}, "Draw a card.")
    enabler = _card("en", {}, "Make a token.", board="maybe")
    payoff.oracle_tags = {"fake-payoff-tag"}
    enabler.oracle_tags = {"fake-enabler-tag"}
    row = _row(enabler_oracle_tags=["fake-enabler-tag"], payoff_oracle_tags=["fake-payoff-tag"])

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [row])

    assert extended is rules and themes == []


def test_the_passed_rules_are_never_changed(rules):
    before = (list(rules.keywords), list(rules.relations), dict(rules.relation_weights), set(rules.payoff_links))
    payoff = _card("pay", {}, "Whenever you gain life, draw.")
    enabler = _card("en", {}, "Gain 3 life.")
    row = _row(payoff_patterns=[r"whenever you gain life"], enabler_patterns=[r"gain \d+ life"],
               relations=[{"keyword": "draw", "weight": 3}])

    extended, _ = ai_keywords.apply([payoff, enabler], rules, [row])

    assert extended is not rules
    assert (rules.keywords, rules.relations, rules.relation_weights, rules.payoff_links) == before


def test_digest_changes_when_the_oracle_tags_change():
    base = _row(payoff_oracle_tags=["t"])
    assert ai_keywords.digest([base]) == ai_keywords.digest([_row(payoff_oracle_tags=["t"])])
    assert ai_keywords.digest([base]) != ai_keywords.digest([_row(payoff_oracle_tags=["u"])])
    assert ai_keywords.digest([base]) != ai_keywords.digest([_row(enabler_oracle_tags=["t"])])


def test_digest_changes_with_the_rows_and_is_the_same_for_no_rows():
    row = _row(payoff_patterns=["a"])
    assert ai_keywords.digest([]) == ai_keywords.digest([])
    assert ai_keywords.digest([row]) != ai_keywords.digest([])
    assert ai_keywords.digest([row]) == ai_keywords.digest([_row(payoff_patterns=["a"])])
    assert ai_keywords.digest([row]) != ai_keywords.digest([_row(payoff_patterns=["b"])])


# ---------- database ----------

@pytest.fixture(scope="module")
def conn():
    c = mtg_db.connect(mtg_db.test_database_url(), retries=5, autocommit=True)
    yield c
    c.close()


@pytest.fixture
def clean_rows(conn):
    conn.execute("DELETE FROM llm.ai_keywords WHERE id LIKE 'ai_test_%'")
    yield
    conn.execute("DELETE FROM llm.ai_keywords WHERE id LIKE 'ai_test_%'")


def insert_row(conn, row_id, enabled=True, **fields):
    base = dict(name="Test", definition="d", enabler_description="e", payoff_description="p",
                enabler_patterns=[], payoff_patterns=[], enabler_oracle_tags=[], payoff_oracle_tags=[],
                cards=[], relations=[])
    base.update(fields)
    conn.execute(
        """
        INSERT INTO llm.ai_keywords (id, name, definition, enabler_description, payoff_description,
          enabler_patterns, payoff_patterns, enabler_oracle_tags, payoff_oracle_tags, cards, relations,
          model, source_decklist, enabled)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'test-model', 'test', %s)
        """,
        (row_id, base["name"], base["definition"], base["enabler_description"], base["payoff_description"],
         base["enabler_patterns"], base["payoff_patterns"], base["enabler_oracle_tags"],
         base["payoff_oracle_tags"], Jsonb(base["cards"]), Jsonb(base["relations"]), enabled),
    )


def test_load_gives_enabled_rows_in_id_order(conn, clean_rows):
    insert_row(conn, "ai_test_b", name="B")
    insert_row(conn, "ai_test_a", name="A", payoff_patterns=["x"], cards=[{"oracle_id": "o", "role": "payoff"}])
    insert_row(conn, "ai_test_off", enabled=False)

    rows = [r for r in ai_keywords.load(conn) if r.id.startswith("ai_test_")]

    assert [r.id for r in rows] == ["ai_test_a", "ai_test_b"]
    assert rows[0].payoff_patterns == ["x"] and rows[0].cards == [{"oracle_id": "o", "role": "payoff"}]


def test_load_gives_the_oracle_tag_slugs(conn, clean_rows):
    insert_row(conn, "ai_test_tags", enabler_oracle_tags=["fake-enabler-tag"], payoff_oracle_tags=["fake-payoff"])

    (row,) = [r for r in ai_keywords.load(conn) if r.id == "ai_test_tags"]

    assert row.enabler_oracle_tags == ["fake-enabler-tag"]
    assert row.payoff_oracle_tags == ["fake-payoff"]


def test_load_database_error_gives_empty_result(rules):
    closed = mtg_db.connect(mtg_db.test_database_url(), retries=5, autocommit=True)
    closed.close()
    assert ai_keywords.load(closed) == []


def test_an_enabled_ai_keyword_is_analysed_for_the_deck(conn, rules, clean_rows):
    weights = rules_module.load_power_weights()
    service.ensure_tags(conn, rules)
    request = korvold_request(deck_version_id=960)
    mains = [c.oracle_id for c in request.cards if c.board.value == "main"]
    spells = {r[0] for r in conn.execute(
        "SELECT oracle_id FROM card.cards WHERE oracle_id = ANY(%s) AND type_line NOT LIKE '%%Land%%'", (mains,))}
    payoff_id, enabler_id = [m for m in mains if m in spells][:2]
    insert_row(conn, "ai_test_pair", name="Test Pair",
               cards=[{"oracle_id": payoff_id, "role": "payoff"}, {"oracle_id": enabler_id, "role": "enabler"}],
               relations=[{"keyword": "draw", "weight": 3}])

    result = service.analyse(conn, request, rules, weights)

    (kw,) = [k for k in result.keywords if k.id == "ai_test_pair"]
    assert kw.ai_generated is True
    (payoff,) = [c for c in result.cards if c.oracle_id == payoff_id]
    assert [(t.keyword, t.role.value, t.source.value) for t in payoff.tags if t.keyword == "ai_test_pair"] == [
        ("ai_test_pair", "payoff", "ai")]
    assert "Test Pair" in [t.name for t in result.deck_themes]
    assert any(k.keyword == "ai_test_pair" for k in result.keyword_map.keywords)
    assert service.get_analysis(conn, 960) is not None


def test_a_card_pass_add_gives_the_ai_keyword_role(rules):
    payoff = _card("pay", {}, "Draw a card.")
    enabler = _card("en", {}, "Gain 3 life.")
    payoff.ai_adds = [("ai_lifegain", PAYOFF)]
    row = _row(enabler_patterns=[r"gain \d+ life"])

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [row])

    assert _tags(payoff) == {("ai_lifegain", PAYOFF, "ai")}
    assert _tags(enabler) == {("ai_lifegain", ENABLER, "ai")}
    assert themes == [{"name": "Lifegain", "keywords": ["ai_lifegain"]}]


def test_a_card_pass_add_for_another_keyword_does_not_make_this_one(rules):
    payoff = _card("pay", {}, "Draw a card.")
    enabler = _card("en", {}, "Gain 3 life.")
    payoff.ai_adds = [("ai_other", PAYOFF)]

    extended, themes = ai_keywords.apply([payoff, enabler], rules, [_row(enabler_patterns=[r"gain \d+ life"])])

    assert extended is rules and themes == []
    assert _tags(payoff) == set()


def test_an_ai_answer_in_the_database_gives_the_ai_keyword_role_to_the_deck(conn, rules, clean_rows):
    """Sol Ring enables through its text; Mirkwood Bats pays off only because its stored AI answer adds the keyword."""
    sol_id, sol_text = conn.execute("SELECT oracle_id, oracle_text FROM card.cards WHERE name = 'Sol Ring'").fetchone()
    bats_id, bats_text = conn.execute(
        "SELECT oracle_id, oracle_text FROM card.cards WHERE name = 'Mirkwood Bats'").fetchone()
    insert_row(conn, "ai_test_answered", enabler_patterns=[r"add \{c\}"])
    prompt = ai_tags.current_prompt_version(rules_module.rules_dir())
    answer = {"oracle_id": bats_id, "confirm": [], "remove": [], "add": [
        {"keyword": "ai_test_answered", "role": PAYOFF, "reason": "Pays off when mana is added."}],
        "note": None, "confidence": "high"}
    conn.execute(
        "INSERT INTO llm.card_llm_tags (oracle_id, prompt_version, oracle_text_hash, model, confidence, result) "
        "VALUES (%s, %s, %s, 'test-model', 'high', %s) "
        "ON CONFLICT (oracle_id, prompt_version) DO UPDATE SET oracle_text_hash = EXCLUDED.oracle_text_hash, "
        "result = EXCLUDED.result",
        (bats_id, prompt, ai_tags.oracle_text_hash(bats_text), Jsonb(answer)),
    )
    try:
        deck = cards_module.load_deck_cards(conn, [(sol_id, 1, "main"), (bats_id, 1, "main")], rules)
        assert ("ai_test_answered", PAYOFF) in [a for a in deck[1].ai_adds]

        extended, themes = ai_keywords.apply(list(deck), rules, ai_keywords.load(conn))

        assert _tags(deck[1]) == {("ai_test_answered", PAYOFF, "ai")}
        assert _tags(deck[0]) == {("ai_test_answered", ENABLER, "ai")}
        assert themes == [{"name": "Test", "keywords": ["ai_test_answered"]}]
    finally:
        conn.execute("DELETE FROM llm.card_llm_tags WHERE oracle_id = %s", (bats_id,))
