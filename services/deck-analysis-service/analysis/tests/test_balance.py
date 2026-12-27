"""Balance: the counts for both sides of each row, the cards offered for either side, then the endpoints."""

from __future__ import annotations

import dataclasses

from analysis import balance, suggest
from analysis.tests.test_strength import _card
from analysis.tests.test_suggest import CONFIG, THEMES, _many, _share, live  # noqa: F401  (live is a fixture)
from analysis.types import ENABLER, PAYOFF, CardTag


def _ready(cards, rules, *themes, config=THEMES):
    return suggest.PreparedDeck(cards, rules, _share(*themes), config)


def _rows(cards, rules, *themes):
    rows, left = balance.balance_rows(_ready(cards, rules, *themes), CONFIG)
    return {r.pairing.keyword.id: (len(r.enabler_ids), len(r.payoff_ids)) for r in rows}, left


def test_both_sides_are_counted_and_a_card_can_be_on_both(live):  # noqa: F811
    both = _card("both", {"theft": ENABLER})
    both.tags = [CardTag("theft", ENABLER, "regex"), CardTag("theft", PAYOFF, "regex")]
    rows, left = _rows([*_many("e", 3, {"theft": ENABLER}), both], live, "Theft")
    assert rows == {"theft": (4, 1)}
    assert left == []


def test_cards_that_enable_by_type_count_in_every_row(live):  # noqa: F811
    spells = _many("i", 5, {}, type_line="Instant")
    for card in spells:
        card.tags = [CardTag("spells", ENABLER, "type")]
    rows, _ = _rows(spells, live, "Spellslinger")
    assert rows["spellslinger"] == (5, 0)


def test_lands_do_not_count_and_a_theme_without_rows_is_named(live):  # noqa: F811
    cards = _many("l", 4, {"theft": ENABLER}, type_line="Land") + _many("p", 2, {"lifegain_payoff": PAYOFF})
    rows, left = _rows(cards, live, "Theft", "Lifegain")
    assert rows == {"lifegain_payoff": (0, 2)}
    assert left == ["Theft"]


def test_rows_follow_the_theme_order_then_the_card_count(live):  # noqa: F811
    cards = _many("t", 1, {"theft": ENABLER}) + _many("p", 5, {"lifegain_payoff": PAYOFF})
    assert list(_rows(cards, live, "Theft", "Lifegain")[0]) == ["theft", "lifegain_payoff"]


def test_a_card_is_offered_in_every_row_and_side_it_fits_within_the_limits(live):  # noqa: F811
    rows, _ = balance.balance_rows(_ready(_many("e", 3, {"theft": ENABLER}), live, "Theft"), CONFIG)
    enablers = _many("x", 12, {"theft": ENABLER})
    payoff, land = _card("pay", {"theft": PAYOFF}), _card("land", {"theft": ENABLER}, type_line="Land")
    scored = [suggest.Suggestion(c, 1, [], []) for c in [land, *enablers, payoff]]
    got = balance.pick_cards(rows, scored, lambda c: c is not enablers[0], CONFIG)["theft"]
    assert got[0] == enablers[1:1 + CONFIG["cards_per_gap"]]
    assert got[1] == [payoff]


def test_every_named_keyword_has_a_title_and_others_use_their_own_name(live):  # noqa: F811
    assert all(set(words) == {"title", "feeds", "pays"} for words in CONFIG["gap_words"].values())
    [theft] = [k for k in live.keywords if k.id == "theft"]
    assert suggest.row_title(theft, CONFIG) == "Theft"
    assert suggest.row_title(dataclasses.replace(theft, id="ai_new", name="Made up"), CONFIG) == "Made up"


def test_the_endpoints_agree_and_return_trial_cards_with_what_they_fit():
    from fastapi.testclient import TestClient

    from analysis.tests.test_app import app, korvold_request

    client = TestClient(app)
    for path in ("balance", "balance/cards"):
        assert client.get(f"/analysis/999999998/{path}").status_code == 404
    request = korvold_request(deck_version_id=204)
    assert client.post("/analyse", json=request.model_dump(mode="json")).status_code == 200
    counts, cards = client.get("/analysis/204/balance"), client.get("/analysis/204/balance/cards")
    assert (counts.status_code, cards.status_code) == (200, 200), counts.text + cards.text
    counts, cards = counts.json(), cards.json()
    in_deck = {c.oracle_id for c in request.cards}
    assert counts["rows"]
    assert [r["keyword"] for r in counts["rows"]] == [r["keyword"] for r in cards["rows"]]
    assert all(set(r["enabler_ids"] + r["payoff_ids"]) <= in_deck for r in counts["rows"])
    by_id = {c["oracle_id"]: c for c in cards["cards"]}
    assert not in_deck & set(by_id)
    for row in cards["rows"]:
        assert all(row["keyword"] in by_id[i]["enabler_of"] for i in row["enabler_ids"])
        assert all(row["keyword"] in by_id[i]["payoff_of"] for i in row["payoff_ids"])
    engine = client.get("/analysis/204/suggestions/engine").json()
    assert cards["cut_ids"] == [c["oracle_id"] for c in engine["cuts"]]

    tried = next(c["oracle_id"] for g in engine["categories"] for c in g["cards"]
                 if c["oracle_id"] not in by_id and "Land" not in c["type_line"])
    again = client.get("/analysis/204/balance/cards", params={"trial": f"{tried},unknown"}).json()
    assert {c["oracle_id"] for c in again["cards"]} == {*by_id, tried}
