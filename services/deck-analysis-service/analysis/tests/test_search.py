"""Card search for a deck, through the endpoint on the test database."""

from __future__ import annotations

import math

import pytest

from analysis import oracle_tags, search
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
    assert _search(client, text="zzzzqq") == {"total": 0, "cards": [], "like_tags": None}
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


def test_tag_weights_count_rare_tags_more_and_skip_trivia(conn):  # noqa: F811
    weights = oracle_tags.weights(conn)
    known = oracle_tags.tags(conn)
    tagged = conn.execute("SELECT count(DISTINCT oracle_id) FROM card.card_oracle_tags").fetchone()[0]
    assert weights["land-ramp"] == pytest.approx(math.log(tagged / known["land-ramp"].cards))
    assert not any(oracle_tags.skipped(s) for s in weights)
    assert {s for s in known if not oracle_tags.skipped(s)} == set(weights)
    common, rare = sorted(weights, key=lambda s: known[s].cards)[-1], sorted(weights, key=lambda s: known[s].cards)[0]
    assert weights[rare] > weights[common]


def test_cards_like_a_card_share_its_rarest_tags_first(client, conn, deck):  # noqa: F811
    liked = oracle_id(conn, "Tasha, the Witch Queen")
    weights = oracle_tags.weights(conn)
    own = {s for s in _tags(conn, [liked])[liked] if s in weights}
    found = _search(client, like_oracle_id=liked, limit=50)
    assert found["cards"] and found["total"] >= len(found["cards"])
    tags = _tags(conn, [c["oracle_id"] for c in found["cards"]])
    alike = [sum(weights[s] for s in tags[c["oracle_id"]] & own) for c in found["cards"]]
    assert all(a > 0 for a in alike) and alike == sorted(alike, reverse=True)
    for c in found["cards"]:
        assert c["oracle_id"] != liked and c["shared_tags"]
        assert len(c["shared_tags"]) <= 5 and set(c["shared_tags"]) <= tags[c["oracle_id"]] & own
        assert [weights[s] for s in c["shared_tags"]] == sorted((weights[s] for s in c["shared_tags"]), reverse=True)
    assert all(c.get("shared_tags") is None for c in _search(client)["cards"])


def test_cards_like_a_card_keep_the_other_filters(client, conn, deck):  # noqa: F811
    liked = oracle_id(conn, "Tasha, the Witch Queen")
    every = _search(client, like_oracle_id=liked, limit=50)
    creatures = _search(client, like_oracle_id=liked, card_type="creature", limit=50)
    assert creatures["cards"] and creatures["total"] < every["total"]
    assert all("creature" in c["type_line"].lower() for c in creatures["cards"])


def test_cards_like_a_deck_card(client, conn, deck):  # noqa: F811
    liked = oracle_id(conn, "Korvold, Fae-Cursed King")
    found = _search(client, like_oracle_id=liked)
    assert found["cards"] and all(c["shared_tags"] for c in found["cards"])


def test_cards_like_an_unknown_or_untagged_card(client, conn, deck):  # noqa: F811
    response = client.post(URL, json={"like_oracle_id": "00000000-0000-0000-0000-000000000000"})
    assert response.status_code == 422 and "No card has that oracle_id" in response.json()["error"]["message"]
    untagged = conn.execute("SELECT oracle_id, name FROM card.cards c WHERE NOT EXISTS "
                            "(SELECT 1 FROM card.card_oracle_tags co WHERE co.oracle_id = c.oracle_id) LIMIT 1").fetchone()
    assert untagged is not None, "the test database has no card without tags"
    response = client.post(URL, json={"like_oracle_id": untagged[0]})
    assert response.status_code == 422 and f"{untagged[1]} has no oracle tags" in response.json()["error"]["message"]


@pytest.mark.parametrize("slug, skip", [
    ("cycle-dmu-uncommon-legends", True), ("type-errata-hound", True), ("keyword-errata-flash", True),
    ("unique-type-line", True), ("punny-name", True), ("meme", True), ("alliteration", True), ("usg-storyline-in-cards", True),
    ("tutors-by-name", False), ("unique-counters-matter", False), ("land-ramp", False), ("theft-cast", False)])
def test_trivia_tags_are_skipped_unless_kept(slug, skip):
    assert oracle_tags.skipped(slug) is skip


def test_the_lookup_leaves_trivia_out(client):  # noqa: F811
    found = client.get("/oracle-tags", params={"q": "name", "limit": 25}).json()["tags"]
    assert not any(oracle_tags.skipped(t["slug"]) for t in found)


def test_rank_by_tags_puts_the_most_rare_listed_tags_first(client, conn, deck):  # noqa: F811
    listed = ["land-ramp", "spot-removal", "ramp"]
    weights = oracle_tags.weights(conn)
    found = _search(client, oracle_tags=listed, rank_by_tags=True, limit=50)
    plain = _search(client, oracle_tags=listed, limit=50)
    assert found["cards"] and found["total"] == plain["total"]
    tags = _tags(conn, [c["oracle_id"] for c in found["cards"]])
    held = [sum(weights[s] for s in tags[c["oracle_id"]] & set(listed)) for c in found["cards"]]
    assert held == sorted(held, reverse=True)
    for c in found["cards"]:
        assert c["shared_tags"] and set(c["shared_tags"]) <= tags[c["oracle_id"]] & set(listed)
    assert all(c.get("shared_tags") is None for c in plain["cards"])


def test_rank_by_tags_needs_tags_and_the_lookup_gives_up_to_40(client, deck):  # noqa: F811
    response = client.post(URL, json={"rank_by_tags": True})
    assert response.status_code == 422 and "needs oracle_tags" in response.json()["error"]["message"]
    assert len(client.get("/oracle-tags", params={"q": "creature", "limit": 40}).json()["tags"]) > 25
    assert client.get("/oracle-tags", params={"q": "creature", "limit": 41}).status_code == 422


def test_cards_like_a_card_say_its_own_tags_rarest_first(client, conn, deck):  # noqa: F811
    liked = oracle_id(conn, "Tasha, the Witch Queen")
    weights = oracle_tags.weights(conn)
    own = _search(client, like_oracle_id=liked)["like_tags"]
    assert set(own) == {s for s in _tags(conn, [liked])[liked] if s in weights}
    assert [weights[s] for s in own] == sorted((weights[s] for s in own), reverse=True)
    assert _search(client).get("like_tags") is None
