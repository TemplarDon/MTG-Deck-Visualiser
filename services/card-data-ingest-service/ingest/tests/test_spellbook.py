"""Commander Spellbook parsing, using the fixture file. No network."""

import os
from pathlib import Path

from ingest import spellbook

FIXTURES = Path(os.environ.get("FIXTURES_DIR", "/app/fixtures"))


def test_spellbook_parse():
    path = FIXTURES / "spellbook" / "variants-mini.json"
    assert spellbook.read_timestamp(path) == "2026-12-10T00:00:00+00:00"

    variants = list(spellbook.iter_variants(path))
    assert len(variants) == 5  # one of them, fixture-draft, has status D

    loaded = [v for v in variants if spellbook.is_ok(v)]
    rows = {r[0]: r for r in (spellbook.combo_row(v) for v in loaded)}
    assert len(rows) == 4
    assert "fixture-draft" not in rows

    first = rows["513-5034--46"]
    assert first[2] == 2  # card_count = number of uses
    assert first[3] is None  # empty manaNeeded becomes null
    assert first[4] == ["Infinite colorless mana", "Infinite storm count"]
    assert rows["fixture-3"][2] == 3
    assert rows["fixture-3"][4] == ["Infinite damage"]


def test_combo_card_rows_sum_duplicate_uses():
    variant = {
        "id": "dup-1",
        "uses": [
            {"card": {"oracleId": "o-a"}, "quantity": 1, "mustBeCommander": False},
            {"card": {"oracleId": "o-a"}, "quantity": 2, "mustBeCommander": True},
            {"card": {"oracleId": None}, "quantity": 1},
        ],
    }
    assert spellbook.combo_card_rows(variant) == [("dup-1", "o-a", 3, True)]
