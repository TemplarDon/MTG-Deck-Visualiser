"""Tests for analysis.tagging against the database in TEST_DATABASE_URL (built by scripts/test-db.sh)."""

from __future__ import annotations

import pytest

from analysis import rules as rules_module
from analysis import tagging
from mtg_common import db as mtg_db


@pytest.fixture(scope="module")
def rules():
    return rules_module.load()


@pytest.fixture(scope="module")
def conn():
    c = mtg_db.connect(mtg_db.test_database_url(), retries=5, autocommit=True)
    yield c
    c.close()


@pytest.fixture(scope="module")
def built(conn, rules):
    """Tags are rebuilt once for the module, so tags_for has data to read."""
    tagging.rebuild(conn, rules)
    return True


def oracle_id(conn, name: str) -> str:
    row = conn.execute("SELECT oracle_id FROM card.cards WHERE name = %s", (name,)).fetchone()
    assert row is not None, f"{name} is not in the test database"
    return row[0]


def test_prepare_text():
    text = "Whenever Blood Artist or another creature dies, target player loses 1 life and you gain 1 life."
    assert tagging.prepare_text(text, "Blood Artist").startswith("whenever ~ or another creature dies")
    assert tagging.prepare_text(None, "Sol Ring") == ""

    # A split card: both halves are replaced, and the full name is replaced too.
    split = tagging.prepare_text("Fire deals 2 damage. Ice taps target permanent.", "Fire // Ice")
    assert split == "~ deals 2 damage. ~ taps target permanent."


# (card name, [(keyword, role or None)]). A role of None means any role.
GOLDEN = [
    ("Viscera Seer", [("sac_outlet", "enabler")]),
    ("Blood Artist", [("dies_trigger", "payoff")]),
    ("Korvold, Fae-Cursed King", [("sac_outlet", None), ("sac_trigger", None), ("draw", None)]),
    ("Mayhem Devil", [("sac_trigger", "payoff")]),
    ("Sol Ring", [("ramp", None)]),
    ("Witch's Oven", [("sac_outlet", None), ("makes_tokens", None), ("food", None)]),
    ("Village Rites", [("sac_outlet", None), ("draw", None)]),
    ("Bloodghast", [("recursion", None)]),
    ("Damnation", [("wipe", None)]),
    ("Toxic Deluge", [("wipe", None)]),
    ("Blasphemous Act", [("wipe", None)]),
    ("Demonic Tutor", [("tutor", None)]),
    ("Cultivate", [("ramp", None)]),
    ("Deadly Dispute", [("sac_outlet", None), ("treasure", None), ("draw", None)]),
    ("Skullclamp", [("dies_trigger", None), ("draw", None)]),
    ("Pitiless Plunderer", [("dies_trigger", None), ("treasure", None)]),
    ("Bitterblossom", [("makes_tokens", None)]),
    ("Worldly Tutor", [("tutor", None)]),
    ("Beast Within", [("removal", None)]),
    ("Mystical Tutor", [("tutor", None)]),
    ("Kodama's Reach", [("ramp", None)]),
    ("Gilded Goose", [("food", None), ("makes_tokens", None)]),
    ("Carrion Feeder", [("sac_outlet", None)]),
    ("Eternal Witness", [("recursion", None)]),
    ("Smothering Tithe", [("treasure", None)]),
    ("Goblin Bombardment", [("sac_outlet", None)]),
    ("Grave Pact", [("dies_trigger", "payoff")]),
    ("Old Gnawbone", [("treasure", None)]),
]


@pytest.mark.parametrize("name,expected", GOLDEN, ids=[g[0] for g in GOLDEN])
def test_golden_tags(conn, rules, built, name, expected):
    tags = tagging.tags_for(conn, [oracle_id(conn, name)], rules)[oracle_id(conn, name)]
    have = {(t.keyword, t.role) for t in tags}
    for keyword, role in expected:
        if role is None:
            assert any(k == keyword for k, _ in have), f"{name} should have {keyword}: {sorted(have)}"
        else:
            assert (keyword, role) in have, f"{name} should have {keyword} ({role}): {sorted(have)}"


def test_land_excluded(conn, rules, built):
    """A land whose ability adds mana is never tagged ramp (ramp excludes Land)."""
    land = tagging.tag_card("Bojuka Bog", "Land", "{T}: Add {B}.", set(), rules)
    assert "ramp" not in {t.keyword for t in land}
    # Same text on a non-land is tagged, so the check above is not vacuous.
    artifact = tagging.tag_card("Bojuka Bog", "Artifact", "{T}: Add {B}.", set(), rules)
    assert "ramp" in {t.keyword for t in artifact}
    stored = tagging.tags_for(conn, [oracle_id(conn, "Bojuka Bog")], rules)
    assert "ramp" not in {t.keyword for t in stored[oracle_id(conn, "Bojuka Bog")]}


def test_signals(conn, rules):
    def signals(name):
        row = conn.execute(
            "SELECT type_line, oracle_text, array_agg(t.slug) FILTER (WHERE t.slug IS NOT NULL) "
            "FROM card.cards c LEFT JOIN card.card_oracle_tags co ON co.oracle_id = c.oracle_id "
            "LEFT JOIN card.oracle_tags t ON t.id = co.tag_id WHERE c.name = %s GROUP BY c.oracle_id",
            (name,),
        ).fetchone()
        assert row is not None, name
        return tagging.signals_for(row[1], name, set(row[2] or []), rules)

    assert "extra_turn" in signals("Time Warp")
    assert "mass_land_denial" in signals("Armageddon")
    assert signals("Sol Ring") == set()


def test_rebuild(conn, rules):
    result = tagging.rebuild(conn, rules)
    assert result["rules_version"] == rules.version
    assert result["cards_tagged"] >= 150
    assert result["seconds"] < 30

    total_rows = conn.execute("SELECT count(*) FROM analysis.card_mechanics").fetchone()[0]
    assert total_rows == result["tags_written"] > 0
    tagged = conn.execute(
        "SELECT count(DISTINCT oracle_id) FROM analysis.card_mechanics"
    ).fetchone()[0]
    assert tagged >= 150

    assert tagging.current_rules_version(conn) == rules.version
    stored = conn.execute(
        "SELECT rules_version FROM analysis.mechanic_rules WHERE rules_version = %s", (rules.version,)
    ).fetchone()
    assert stored is not None

    # One tag per (keyword, role) after tags_for, even if both sources wrote a row.
    all_ids = [r[0] for r in conn.execute("SELECT oracle_id FROM card.cards").fetchall()]
    by_card = tagging.tags_for(conn, all_ids, rules)
    for tags in by_card.values():
        pairs = [(t.keyword, t.role) for t in tags]
        assert len(pairs) == len(set(pairs))


def test_oracle_tag_counts_on_an_excluded_card_type(rules):
    keyword = next(k for k in rules.keywords if k.id == "ramp")
    tags = tagging.tag_card("Some Land", "Land", "", {keyword.oracle_tags[0]}, rules)
    assert any(t.keyword == "ramp" and t.source == "oracle_tag" for t in tags)
