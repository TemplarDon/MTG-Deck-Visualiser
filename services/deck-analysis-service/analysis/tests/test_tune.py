"""Tests for analysis.tune: the "before" score is the analyse() score, a changed weight changes "after",
and nothing is written. Runs against mtg_test_analysis (built by scripts/test-db.sh)."""

import copy
import csv

import pytest
import yaml

from analysis import rules as rules_module
from analysis import service, tune
from analysis.tests.test_service import korvold_request
from mtg_common import db as mtg_db

VERSION = 9101  # a deck version id that only this file uses
_CONNECT = mtg_db.connect  # kept before any monkeypatch replaces it


@pytest.fixture(scope="module")
def conn():
    c = mtg_db.connect(mtg_db.test_database_url(), retries=5)
    yield c
    c.rollback()
    c.close()


@pytest.fixture(scope="module")
def analysed(conn):
    """Analyse the Korvold deck once with the config weights; this stores the result, as the app does."""
    rules = rules_module.load()
    service.ensure_tags(conn, rules)
    return service.analyse(conn, korvold_request(VERSION), rules, rules_module.load_power_weights())


def _row(table, version=VERSION):
    matches = [row for row in table if row[0].split(" ", 1)[0] == str(version)]
    assert len(matches) == 1, f"deck {version} not in the table"
    return matches[0]


def _redirect_db(monkeypatch):
    """main() opens its own connection; point it at the test database."""
    monkeypatch.setattr(tune.mtg_db, "connect", lambda *a, **k: _CONNECT(mtg_db.test_database_url(), retries=5))


def _weights_file(tmp_path, change):
    data = copy.deepcopy(rules_module.load_power_weights())
    change(data)
    path = tmp_path / "weights.yaml"
    # bands keys are plain ints in the YAML file
    data["bands"] = {int(k): v for k, v in data["bands"].items()}
    data["inputs"].pop("mana_base", None)
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return path


def test_before_equals_analyse(conn, analysed):
    rules = rules_module.load()
    weights = rules_module.load_power_weights()
    table, _, failed = tune.tune_all(conn, rules, weights, weights)
    row = _row(table)

    assert failed == 0
    assert row[1] == f"{analysed.power.score:.1f}"
    assert row[4] == f"{analysed.power.raw_score:.1f}"
    assert row[2] == row[1] and row[3] == "0.0"  # same weights: no change
    for sub in analysed.power.subscores:
        assert f"{sub.value:.1f}->{sub.value:.1f}" in row[6:]


def test_changed_weight_changes_after(conn, analysed, tmp_path):
    rules = rules_module.load()
    before = rules_module.load_power_weights()

    def only_interaction(data):
        for key in data["weights"]:
            data["weights"][key] = 0.0
        data["weights"]["interaction"] = 1.0

    after = rules_module.load_power_weights(_weights_file(tmp_path, only_interaction))
    table, _, _ = tune.tune_all(conn, rules, before, after)
    row = _row(table)

    interaction = float(row[8].split("->")[0])  # Interaction is the third sub-score
    # With all the weight on Interaction, the unclamped "after" score is the Interaction value.
    assert row[5] == f"{interaction:.1f}"
    assert row[5] != row[4]


def test_main_writes_csv_and_nothing_else(conn, analysed, tmp_path, monkeypatch, capsys):
    _redirect_db(monkeypatch)
    conn.rollback()
    before = conn.execute(
        "SELECT deck_version_id, computed_at, result::text, inputs::text FROM analysis.deck_analysis ORDER BY 1"
    ).fetchall()

    weights_path = _weights_file(tmp_path, lambda data: data["weights"].update(speed=3.0))
    out = tmp_path / "out.csv"
    assert tune.main(["--weights", str(weights_path), "--csv", str(out)]) == 0

    conn.rollback()
    after = conn.execute(
        "SELECT deck_version_id, computed_at, result::text, inputs::text FROM analysis.deck_analysis ORDER BY 1"
    ).fetchall()
    assert after == before  # no inserts, updates or deletes

    with out.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.reader(fh))
    assert rows[0][:6] == tune.HEADER
    assert any(r[0].split(" ", 1)[0] == str(VERSION) for r in rows[1:])
    assert "0 failed" in capsys.readouterr().out
