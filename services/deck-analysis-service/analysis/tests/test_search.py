"""Card search for a deck, through the endpoint on the test database."""

from __future__ import annotations

import pytest

from analysis import search
from analysis.tests.test_app import client  # noqa: F401  (fixture)
from analysis.tests.test_service import conn, korvold_request, oracle_id  # noqa: F401  (fixture)

VERSION = 231
URL = f"/analysis/{VERSION}/search"


@pytest.fixture(scope="module")
def deck(client):  # noqa: F811
    response = client.post("/analyse", json=korvold_request(deck_version_id=VERSION).model_dump(mode="json"))
    assert response.status_code == 200, response.text
    return response.json()


def _search(client, **body):  # noqa: F811
    response = client.post(URL, json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_results_are_legal_in_colour_and_not_in_the_deck(client, conn, deck):  # noqa: F811
    found = _search(client, limit=50)
    ids = [c["oracle_id"] for c in found["cards"]]
    assert len(ids) == 50 and found["total"] > 50
    assert not set(ids) & {c["oracle_id"] for c in deck["cards"]}
    rows = conn.execute("SELECT legal_commander, color_identity FROM card.cards WHERE oracle_id = ANY(%s)", (ids,)).fetchall()
    assert all(legal and set(colours) <= set(deck["stats"]["color_identity"]) for legal, colours in rows)


def test_every_filter_must_match(client, deck):  # noqa: F811
    found = _search(client, text="sacrifice creature", card_type="creature", min_mana_value=2, max_mana_value=3, limit=50)
    assert found["cards"]
    for card in found["cards"]:
        text = (card["name"] + card["oracle_text"]).lower()
        assert "sacrifice" in text and "creature" in text and "Creature" in card["type_line"] and 2 <= card["cmc"] <= 3


def test_job_and_theme(client, deck):  # noqa: F811
    ramp = _search(client, job="ramp")
    assert ramp["cards"] and ramp["total"] < _search(client)["total"]
    assert _search(client, theme="aristocrats")["cards"]          # any case
    both = _search(client, job="ramp", theme="Aristocrats")
    assert both["total"] <= ramp["total"]


@pytest.mark.parametrize("body,says", [({"job": "nope"}, "board_wipes"), ({"theme": "nope"}, "Aristocrats"), ({"limit": 0}, "limit")])
def test_bad_filters_say_what_exists(client, deck, body, says):  # noqa: F811
    response = client.post(URL, json=body)
    assert response.status_code == 422 and says in response.json()["error"]["message"]


def test_most_played_first(client, deck):  # noqa: F811
    fit, played = (_search(client, limit=50, most_played_first=p)["cards"] for p in (False, True))
    ranks = [c.get("edhrec_rank") or 10**9 for c in played]
    assert ranks == sorted(ranks) and [c["name"] for c in fit] != [c["name"] for c in played]


def test_nothing_found_and_unknown_version(client, deck):  # noqa: F811
    assert _search(client, text="zzzzqq") == {"total": 0, "cards": []}
    assert client.post("/analysis/999999999/search", json={}).status_code == 404


def test_cards_over_the_target_bracket_are_marked(client, deck):  # noqa: F811
    found = _search(client, target_bracket=2, limit=50, text="search your library")["cards"]
    assert all(c["over_bracket"] for c in found if c["game_changer"])


def test_the_last_deck_is_kept_between_searches(client, deck, monkeypatch):  # noqa: F811
    monkeypatch.setattr(search, "_last", None)
    calls = []
    real = search.suggest.prepare
    monkeypatch.setattr(search.suggest, "prepare", lambda *a: calls.append(1) or real(*a))
    _search(client, job="ramp")
    _search(client, job="removal")
    assert len(calls) == 1


def test_what_if_says_what_raises_the_bracket(client, conn, deck):  # noqa: F811
    row = conn.execute(
        "SELECT oracle_id, name FROM card.cards WHERE game_changer AND legal_commander AND color_identity <@ %s::text[] "
        "AND NOT oracle_id = ANY(%s) ORDER BY name LIMIT 1",
        (deck["stats"]["color_identity"], [c["oracle_id"] for c in deck["cards"]])).fetchone()
    if row is None:
        pytest.skip("no Game Changer outside the deck in the test cards")
    response = client.post(f"/analysis/{VERSION}/what-if", json={
        "add": [row[0]], "cut": [], "intent": {}, "settings": {"extra_turn_threshold": 2}})
    before, after = response.json()["before"], response.json()["after"]
    assert after["bracket_reasons"] != before["bracket_reasons"]
    assert any("Game Changer" in r for r in after["bracket_reasons"])


def _tags(conn, ids):  # noqa: F811
    rows = conn.execute("SELECT co.oracle_id, t.slug FROM card.card_oracle_tags co JOIN card.oracle_tags t ON t.id = co.tag_id "
                        "WHERE co.oracle_id = ANY(%s)", (ids,)).fetchall()
    out: dict[str, set[str]] = {}
    for oracle_id, slug in rows:
        out.setdefault(oracle_id, set()).add(slug)
    return out


def test_oracle_tags_filter_and_two_tags_are_either(client, conn, deck):  # noqa: F811
    ramp = _search(client, oracle_tags=["land-ramp"], limit=50)
    removal = _search(client, oracle_tags=["spot-removal"], limit=50)
    assert ramp["cards"] and removal["cards"]
    tags = _tags(conn, [c["oracle_id"] for c in ramp["cards"]])
    assert all("land-ramp" in tags[c["oracle_id"]] for c in ramp["cards"])
    either = _search(client, oracle_tags=["land-ramp", "spot-removal"], limit=50)
    both = {c["oracle_id"] for c in ramp["cards"]} & {c["oracle_id"] for c in removal["cards"]}
    assert either["total"] == ramp["total"] + removal["total"] - len(both)


def test_an_unknown_oracle_tag_names_close_ones(client, deck):  # noqa: F811
    response = client.post(URL, json={"oracle_tags": ["land-rampp"]})
    message = response.json()["error"]["message"]
    assert response.status_code == 422 and "land-rampp" in message and "land-ramp," in message + ","


def test_oracle_tags_by_words(client):  # noqa: F811
    found = client.get("/oracle-tags", params={"q": "ramp"}).json()["tags"]
    slugs = [t["slug"] for t in found]
    assert "land-ramp" in slugs and len(slugs) <= 10 and all(t["cards"] > 0 for t in found)
    assert [t["slug"] for t in client.get("/oracle-tags", params={"q": "lands that ramp"}).json()["tags"]][0] == "land-ramp"
    assert client.get("/oracle-tags", params={"q": "zzzzqq"}).json() == {"tags": []}
    assert client.get("/oracle-tags", params={"q": ""}).status_code == 422
