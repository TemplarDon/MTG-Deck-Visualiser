"""HTTP route tests for analysis.app, through FastAPI's TestClient, against the mtg_test_analysis database."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from analysis import rules as rules_module
from mtg_common import db as mtg_db

# The app reads DATABASE_URL; point it at the test database.
# Always replace it: in the container Compose has already set it to the live database.
os.environ["DATABASE_URL"] = mtg_db.test_database_url()

from analysis.app import app  # noqa: E402  (must follow the env setup above)
from analysis.tests.test_service import korvold_request  # noqa: E402

DECK_ID = 201
UNKNOWN_CARD = "00000000-0000-0000-0000-000000000000"


@pytest.fixture(scope="module")
def client():
    return TestClient(app)


@pytest.fixture(scope="module")
def analysed(client):
    """Analyse the Korvold deck once through the API; returns the response JSON."""
    response = client.post("/analyse", json=korvold_request(deck_version_id=DECK_ID).model_dump(mode="json"))
    assert response.status_code == 200, response.text
    return response.json()


def find_card(analysis: dict, group: str | None = None, board: str | None = None) -> str:
    for card in analysis["cards"]:
        if (group is None or card["group"] == group) and (board is None or card["board"] == board):
            return card["oracle_id"]
    raise AssertionError(f"no card with group={group} board={board}")


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_app_routes(client, analysed):
    # POST /analyse returned a DeckAnalysis for this version.
    assert analysed["deck_version_id"] == DECK_ID

    # GET /analysis/{id}: stored result; unknown id gives the shared error shape.
    stored = client.get(f"/analysis/{DECK_ID}")
    assert stored.status_code == 200
    assert stored.json()["deck_version_id"] == DECK_ID

    missing = client.get("/analysis/999999999")
    assert missing.status_code == 404
    assert missing.json() == {
        "error": {"code": "not_found", "message": "This deck version hasn't been analysed yet."}
    }

    # Focus on the commander works and ranks it; focus on a land is 404.
    commander = find_card(analysed, group="Commander")
    focus = client.get(f"/analysis/{DECK_ID}/focus", params={"oracle_id": commander})
    assert focus.status_code == 200
    assert focus.json()["rank"] >= 1

    land = find_card(analysed, group="Land")
    land_focus = client.get(f"/analysis/{DECK_ID}/focus", params={"oracle_id": land})
    assert land_focus.status_code == 404
    assert land_focus.json()["error"]["code"] == "not_found"


def test_focus_depth_out_of_range_is_422(client, analysed):
    commander = find_card(analysed, group="Commander")
    response = client.get(f"/analysis/{DECK_ID}/focus", params={"oracle_id": commander, "depth": 3})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_unknown_card_in_analyse_is_422(client):
    body = korvold_request(deck_version_id=DECK_ID + 1).model_dump(mode="json")
    body["cards"].append({"oracle_id": UNKNOWN_CARD, "qty": 1, "board": "main"})
    response = client.post("/analyse", json=body)
    assert response.status_code == 422
    error = response.json()["error"]
    assert error["code"] == "validation_failed"
    assert UNKNOWN_CARD in error["message"]


def test_another_extra_turn_threshold_makes_the_stored_result_out_of_date(client, analysed):
    used = korvold_request(deck_version_id=DECK_ID).settings.extra_turn_threshold
    assert client.get(f"/analysis/{DECK_ID}?extra_turn_threshold={used}").status_code == 200
    assert client.get(f"/analysis/{DECK_ID}?extra_turn_threshold={used + 1}").status_code == 404


def test_another_analysis_version_makes_the_stored_result_out_of_date(client, analysed, monkeypatch):
    monkeypatch.setattr(rules_module, "analysis_version", lambda: "changed")
    assert client.get(f"/analysis/{DECK_ID}").status_code == 404


def test_purge_deletes_stored_analyses(client, analysed):
    assert client.get(f"/analysis/{DECK_ID}").status_code == 200

    response = client.post("/purge", json={"deck_version_ids": [DECK_ID, 999999998]})

    assert response.json() == {"deleted": 1}
    assert client.get(f"/analysis/{DECK_ID}").status_code == 404
