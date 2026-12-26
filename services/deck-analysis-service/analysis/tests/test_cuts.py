"""Cuts and the before-and-after comparison: the rules on small decks, then the endpoints on the test database."""

from __future__ import annotations

import pytest

from analysis import rules as rules_module
from analysis import cuts, suggest
from analysis.tests.test_strength import _card
from analysis.types import ENABLER, PAYOFF, DeckCombo
from mtg_common.analysis_models import Direction, SynergyEdge

CONFIG = rules_module.load_suggestion_rules()
THEMES = {"points": {"payoff": 3, "enabler": 2, "type": 1}, "themes": [{"name": "Theft", "keywords": ["theft"]}]}
SHARE = [{"name": "Theft", "percent": 30}]


def _deck(*cards):
    return [_card("boss", {}, board="commander"), *cards]


def _cuts(cards, keep=None, combos=(), first=(), factors=None, config=CONFIG):
    keep = {c.oracle_id: 1.0 for c in cards} | (keep or {})
    return [c.oracle_id for c in cuts.rank_cuts(cards, list(combos), keep, set(first), factors or {}, config)]


def test_the_least_useful_card_goes_first_and_never_the_commander():
    assert _cuts(_deck(_card("a", {}), _card("b", {})), {"a": 9, "b": 2, "boss": 0}) == ["b", "a"]


def test_combo_pieces_lands_and_the_maybeboard_are_left_out():
    combo = DeckCombo(id="c", card_count=2, oracle_ids=("a", "x"))
    cards = _deck(_card("a", {}), _card("b", {}), _card("land", {}, type_line="Land"), _card("m", {}, board="maybe"))
    assert _cuts(cards, combos=[combo]) == ["b"]


def test_the_oversupplied_side_is_easier_to_cut_and_the_short_side_harder():
    cards = _deck(_card("a", {}), _card("b", {}), _card("c", {}))
    assert _cuts(cards, {"a": 4, "b": 5, "c": 3}, factors={"b": 0.5, "c": 2}) == ["b", "a", "c"]


def _gap(balance, missing=PAYOFF, payoffs=(), enablers=("a",)):
    return suggest.Gap("theft", "Theft", "Theft", missing, payoffs, enablers, frozenset(("theft",)), balance)


def test_a_small_gap_makes_cards_less_easy_to_cut_but_protects_the_short_side_in_full():
    floor = CONFIG["oversupplied_factor"]
    assert suggest.gap_factors([_gap(0.9, payoffs=("p",))], CONFIG) == {"a": 0.9, "p": 1 / floor}
    assert suggest.gap_factors([_gap(0.1)], CONFIG) == {"a": floor}
    # The worst gap counts, and a card on both sides of big gaps is neither easier nor harder to cut.
    assert suggest.gap_factors([_gap(0.9), _gap(0.7)], CONFIG) == {"a": 0.7}
    assert suggest.gap_factors([_gap(0.1, payoffs=("a",))], CONFIG) == {"a": 1}


def test_a_job_is_worth_more_when_few_cards_do_it():
    def need(count):
        cards = _deck(*(_card(f"r{i}", {"removal": ENABLER}) for i in range(count)))
        return suggest.job_need("removal", suggest.job_counts(cards, CONFIG), CONFIG)

    least = suggest.job_minimums(CONFIG)["removal"]
    low, high = CONFIG["job_need_range"]
    assert (need(1), need(least), need(2 * least), need(20 * least)) == (high, 2, 1, low)
    assert suggest.job_need("tutor", {}, CONFIG) == 1


def test_cards_that_break_the_bracket_go_first():
    assert _cuts(_deck(_card("a", {}), _card("b", {})), {"a": 1, "b": 9}, first=["b"]) == ["b", "a"]


@pytest.mark.parametrize("count, expected", [(10, ["r0", "r1", "a"]), (8, ["a"]), (5, ["a"])])
def test_the_whole_list_keeps_the_ramp_minimum(count, expected):
    ramp = [_card(f"r{i}", {"ramp": ENABLER}) for i in range(count)]
    assert _cuts(_deck(_card("a", {}), *ramp), {c.oracle_id: 0 for c in ramp}) == expected


def test_the_list_has_a_limit():
    cards = _deck(*(_card(f"c{i}", {}) for i in range(9)))
    assert len(_cuts(cards, config={**CONFIG, "max_cuts": 4})) == 4


def test_what_a_card_is_worth_keeping_for():
    boss = _card("boss", {}, board="commander")
    cards = [boss, _card("theme", {"theft": PAYOFF}), _card("job", {"ramp": ENABLER}), _card("friend", {}), _card("idle", {})]
    edge = SynergyEdge(a="boss", b="friend", keyword_a="x", keyword_b="y", weight=3, direction=Direction.none,
                       strength=80, combo=False)
    keep = suggest.keep_values(cards, [edge], {c.oracle_id: 100 for c in cards}, 30000, SHARE, THEMES, CONFIG)
    assert keep["idle"] == 0
    assert keep["theme"] > keep["job"] > 0
    assert keep["friend"] == pytest.approx(CONFIG["synergy_support"] + 0.8 * CONFIG["commander_support"])


def test_the_cut_reason():
    def reason(card, supported=(), gaps=(), bracket=None, removal=0):
        counts = {**dict.fromkeys(suggest.job_minimums(CONFIG), 0), "removal": removal}
        return suggest.cut_reason(card, list(supported), list(gaps), bracket, counts, CONFIG)

    none = "It supports none of the main themes."
    assert reason(_card("b", {}), gaps=[_gap(0.1)]) == none
    assert reason(_card("a", {}), ["Theft"], [_gap(0.1)]) == (
        "It only supports Theft. The deck has more cards that take opponents' cards, or sacrifice them than it can use.")
    assert reason(_card("a", {}), ["Theft"], [_gap(0.9)]) == "It only supports Theft."  # too small a gap to blame
    removal = _card("r", {"removal": ENABLER})
    assert reason(removal, removal=9) == f"{none} The deck has 9 removal cards; about 5 is the minimum."
    assert reason(removal, removal=5) == none
    assert reason(_card("b", {}), bracket=2) == "It pushes the deck above Bracket 2."


# ---- the endpoints ------------------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def client():
    from fastapi.testclient import TestClient

    from analysis.tests.test_app import app

    return TestClient(app)


@pytest.fixture(scope="module")
def deck_cards(client):
    from analysis.tests.test_app import korvold_request

    response = client.post("/analyse", json=korvold_request(deck_version_id=203).model_dump(mode="json"))
    assert response.status_code == 200
    return response.json()["cards"]


def _what_if(client, add=(), cut=(), version=203):
    return client.post(f"/analysis/{version}/what-if", json={
        "add": list(add), "cut": list(cut), "intent": {}, "settings": {"extra_turn_threshold": 2}})


def test_the_cuts_are_a_list_of_their_own(client, deck_cards):
    body = client.get("/analysis/203/suggestions/engine").json()
    ids = [c["oracle_id"] for c in body["cuts"]]
    spells = {c["oracle_id"] for c in deck_cards if c["board"] == "main" and c["group"] != "Land"}
    assert ids and len(ids) == len(set(ids)) and set(ids) <= spells
    assert all("cuts" not in c for part in body["gaps"] + body["categories"] for c in part["cards"])


def test_a_change_changes_only_the_answer(client, deck_cards):
    stored = client.get("/analysis/203").json()
    body = client.get("/analysis/203/suggestions/engine").json()
    add = [c["oracle_id"] for c in body["categories"][0]["cards"][:2]]
    cut = [c["oracle_id"] for c in body["cuts"][:3]]
    total = stored["stats"]["total_cards"]
    # Adds and cuts are independent: either alone, or different numbers of each.
    for a, c in ((add, []), ([], cut), (add, cut)):
        result = _what_if(client, a, c).json()
        before, after = result["before"], result["after"]
        assert (before["total_cards"], after["total_cards"]) == (total, total + len(a) - len(c))
        assert (before["bracket"], before["power"]) == (stored["bracket"]["estimate"], stored["power"]["score"])
    assert client.get("/analysis/203").json() == stored


def test_no_change_changes_nothing(client, deck_cards):
    result = _what_if(client).json()
    assert result["before"] == result["after"]


def test_changes_the_deck_cannot_make(client, deck_cards):
    main = next(c for c in deck_cards if c["board"] == "main" and c["qty"] == 1)["oracle_id"]
    commander = next(c for c in deck_cards if c["board"] == "commander")["oracle_id"]
    for add, cut in (([main], []), ([], [commander]), ([], [main, main]), ([], ["missing"]), (["missing"], [])):
        assert _what_if(client, add, cut).status_code == 422, (add, cut)
    assert _what_if(client, version=999999998).status_code == 404
