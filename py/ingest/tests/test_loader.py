"""Staging, validation and swap against the test database. Tiny inputs written to tmp_path, no network."""

import json

import pytest

from mtg_common import db
from ingest import loader

ENV = {"MIN_CARDS": "1", "MIN_GC": "0", "MAX_GC": "10", "MIN_COMBOS": "0"}


def _write_json(path, records):
    path.write_text(json.dumps(records), encoding="utf-8")
    return path


def _cards(names):
    return [
        {
            "id": f"id-{i}",
            "oracle_id": f"oracle-{i}",
            "name": name,
            "layout": "normal",
            "type_line": "Artifact",
            "legalities": {"commander": "legal"},
            "set": "tst",
            "collector_number": str(i),
        }
        for i, name in enumerate(names)
    ]


def _printings(names):
    return [
        {
            "id": f"print-{i}",
            "oracle_id": f"oracle-{i}",
            "name": name,
            "set": "tst",
            "collector_number": str(i),
            "lang": "en",
            "rarity": "common",
            "released_at": "2026-01-01",
            "image_uris": {"normal": f"https://cards.scryfall.io/normal/{i}.jpg"},
        }
        for i, name in enumerate(names)
    ]


@pytest.fixture
def conn(monkeypatch):
    for key, value in ENV.items():
        monkeypatch.setenv(key, value)
    c = db.connect(db.test_database_url(), autocommit=False)
    yield c
    c.close()


def _scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]


def test_swap_and_rollback(tmp_path, monkeypatch, conn):
    # First load: two cards, three printings. Validation passes with the low MIN_* overrides.
    loader.load_cards(conn, _write_json(tmp_path / "oracle.json", _cards(["Sol Ring", "Lightning Bolt"])), "v1")
    loader.load_printings(conn, _write_json(tmp_path / "default.json", _printings(["Sol Ring", "Sol Ring", "Lightning Bolt"])), "v1")
    assert _scalar(conn, "SELECT count(*) FROM card.cards") == 2
    assert _scalar(conn, "SELECT count(*) FROM card.printings") == 3
    assert _scalar(conn, "SELECT count(*) FROM card.card_names WHERE is_exact") == 2

    # Second load: validation must fail (MIN_CARDS above the row count).
    monkeypatch.setenv("MIN_CARDS", "100")
    with pytest.raises(loader.ValidationError):
        loader.load_cards(conn, _write_json(tmp_path / "oracle2.json", _cards(["Cunning"])), "v2")

    # Live rows are untouched, the version is still v1, and no staging tables remain.
    names = conn.execute("SELECT name FROM card.cards ORDER BY name").fetchall()
    assert [r[0] for r in names] == ["Lightning Bolt", "Sol Ring"]
    version = conn.execute("SELECT bulk_updated_at FROM card.data_versions WHERE source = 'oracle_cards'").fetchone()[0]
    assert version == "v1"
    leftover = conn.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_schema = 'card' AND right(table_name, 8) = '_staging'"
    ).fetchall()
    assert leftover == []
