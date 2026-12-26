"""Engine suggestions: gaps, what fills them, ranking and the bracket guard, then the endpoint on the test database."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from analysis import rules as rules_module
from analysis import suggest
from analysis.suggest import Listing
from analysis.tests.test_strength import _card
from analysis.types import ENABLER, PAYOFF, CardTag

CONFIG = rules_module.load_suggestion_rules()
THEMES = {
    "points": {"payoff": 3, "enabler": 2, "type": 1},
    "themes": [{"name": "Theft", "keywords": ["theft"]}, {"name": "Taps", "keywords": ["tap_ability", "untap"]},
               {"name": "Spellslinger", "keywords": ["spells", "spellslinger"]},
               {"name": "Lifegain", "keywords": ["lifegain", "lifegain_payoff"]}],
}


@pytest.fixture(scope="module")
def live():
    return rules_module.load(Path(os.environ["LIVE_RULES_DIR"]) / "keywords.yaml")


def _many(prefix, count, keywords, **kwargs):
    return [_card(f"{prefix}{i}", keywords, **kwargs) for i in range(count)]


def _share(*names):
    return [{"name": n, "percent": 100 // len(names)} for n in names]


def _gaps(cards, live, *themes):
    return suggest.find_gaps(cards, live, THEMES, _share(*themes), CONFIG)


def test_many_enablers_and_no_payoff_asks_for_payoffs(live):
    [gap] = _gaps(_many("e", 6, {"theft": ENABLER}), live, "Theft")
    assert (gap.keyword, gap.missing, len(gap.enabler_ids), gap.payoff_ids) == ("theft", PAYOFF, 6, ())
    assert suggest.fills(_card("x", {"theft": PAYOFF}), gap, CONFIG) == ["theft"]
    assert suggest.fills(_card("y", {"theft": ENABLER}), gap, CONFIG) == []


def test_many_payoffs_and_few_enablers_ask_for_enablers_of_related_keywords(live):
    [gap] = _gaps(_many("p", 3, {"lifegain_payoff": PAYOFF}), live, "Lifegain")
    assert (gap.keyword, gap.missing) == ("lifegain_payoff", ENABLER)
    assert suggest.fills(_card("x", {"lifegain": ENABLER}), gap, CONFIG) == ["lifegain"]


def test_a_balanced_theme_has_no_gap(live):
    cards = _many("p", 3, {"theft": PAYOFF}) + _many("e", 6, {"theft": ENABLER})
    assert _gaps(cards, live, "Theft") == []


def test_only_main_themes_have_gaps(live):
    cards = _many("e", 6, {"theft": ENABLER})
    themes = [{"name": n, "percent": p} for n, p in (("Taps", 40), ("Spellslinger", 30), ("Lifegain", 21), ("Theft", 9))]
    assert suggest.find_gaps(cards, live, THEMES, themes, CONFIG) == []


def test_mana_rocks_do_not_need_untappers(live):
    assert _gaps(_many("rock", 5, {"tap_ability": PAYOFF, "ramp": ENABLER}), live, "Taps") == []
    [gap] = _gaps(_many("tapper", 5, {"tap_ability": PAYOFF}), live, "Taps")
    assert gap.missing == ENABLER


def test_instants_alone_do_not_ask_for_spell_payoffs(live):
    cards = _many("i", 20, {}, type_line="Instant")
    for card in cards:
        card.tags = [CardTag("spells", ENABLER, "type")]
    assert _gaps(cards, live, "Spellslinger") == []


def test_lands_and_the_maybeboard_do_not_count(live):
    cards = _many("l", 6, {"theft": ENABLER}, type_line="Land") + _many("m", 6, {"theft": ENABLER}, board="maybe")
    assert _gaps(cards, live, "Theft") == []


def _rank(live, candidates, ranks, allowed=lambda card: True, config=CONFIG):
    gaps = _gaps(_many("e", 6, {"theft": ENABLER}), live, "Theft", "Lifegain")
    listings = {c.oracle_id: Listing(r) for c, r in zip(candidates, ranks)}
    scored = suggest.score_candidates(candidates, listings, _share("Theft", "Lifegain"), THEMES, config)
    [(_, items)] = suggest.rank_gaps(gaps, scored, config, allowed)
    return [i.card.oracle_id for i in items]


def test_theme_support_ranks_first_and_popularity_settles_ties(live):
    plain, both = _card("plain", {"theft": PAYOFF}), _card("both", {"theft": PAYOFF, "lifegain": ENABLER})
    assert _rank(live, [plain, both], [500, 500]) == ["both", "plain"]
    other = _card("other", {"theft": PAYOFF})
    assert _rank(live, [plain, other], [9000, 10]) == ["other", "plain"]


def test_cards_that_are_not_allowed_are_skipped_and_short_lists_stay_short(live):
    cards = _many("c", 3, {"theft": PAYOFF}) + [_card("unrelated", {"lifegain": ENABLER})]
    assert _rank(live, cards, [1, 2, 3, 4], allowed=lambda c: c.oracle_id != "c0") == ["c1", "c2"]


def _categories(candidates, ranks, allowed=lambda card: True):
    listings = {c.oracle_id: Listing(r) for c, r in zip(candidates, ranks)}
    scored = suggest.score_candidates(candidates, listings, _share("Theft", "Lifegain"), THEMES, CONFIG)
    return {c["id"]: [i.card.oracle_id for i in items] for c, items in suggest.rank_categories(scored, CONFIG, allowed)}


def test_a_counterspell_that_plays_into_the_theme_beats_a_plain_one():
    plain = _card("plain", {"counterspell": ENABLER}, type_line="Instant")
    weak = _card("weak", {"counterspell": ENABLER, "lifegain": ENABLER}, type_line="Instant")
    strong = _card("strong", {"counterspell": ENABLER, "lifegain": ENABLER, "theft": PAYOFF}, type_line="Instant")
    found = _categories([plain, weak, strong], [1, 50, 50])
    # The plain one is the most played by far, but only follows the ones that support a theme.
    assert found == {"instants": ["strong", "weak", "plain"], "counterspells": ["strong", "weak", "plain"]}


def test_plain_cards_do_not_take_room_from_theme_cards():
    themed = _many("t", CONFIG["cards_per_category"], {"counterspell": ENABLER, "lifegain": ENABLER}, type_line="Instant")
    found = _categories([_card("plain", {"counterspell": ENABLER}, type_line="Instant"), *themed], range(1, 99))
    assert "plain" not in found["counterspells"]


def test_an_enabler_outside_the_themes_still_fills_a_gap(live):
    themes = {**THEMES, "themes": [{"name": "Lifegain", "keywords": ["lifegain_payoff"]}]}
    share = _share("Lifegain")
    gaps = suggest.find_gaps(_many("p", 3, {"lifegain_payoff": PAYOFF}), live, themes, share, CONFIG)
    card = _card("x", {"lifegain": ENABLER})
    scored = suggest.score_candidates([card], {"x": Listing(5)}, share, themes, CONFIG)
    [(_, items)] = suggest.rank_gaps(gaps, scored, CONFIG, lambda c: True)
    assert [i.card.oracle_id for i in items] == ["x"]


def test_a_card_is_in_every_category_that_fits():
    card = _card("x", {"removal": ENABLER, "draw": ENABLER}, type_line="Artifact Creature — Golem // Land")
    assert suggest.categories_of(card, CONFIG) == ["creatures", "artifacts", "card_advantage", "removal"]


def test_lands_have_a_category_but_fill_no_gap(live):
    land, spell = _card("land", {"theft": PAYOFF}, type_line="Land"), _card("spell", {"theft": PAYOFF})
    assert _categories([land], [5]) == {"lands": ["land"]}
    assert _rank(live, [land, spell], [1, 2]) == ["spell"]


def test_categories_skip_cards_that_are_not_allowed_and_keep_their_length():
    cards = _many("c", CONFIG["cards_per_category"] + 3, {"theft": PAYOFF})
    found = _categories(cards, range(1, 99), allowed=lambda c: c.oracle_id != "c0")["creatures"]
    assert len(found) == CONFIG["cards_per_category"] and "c0" not in found


def test_unranked_cards_score_lowest_but_still_count():
    assert suggest.popularity(None, 1000) == 0
    assert suggest.popularity(1, 1000) == 1
    assert suggest.score({"Theft": 20}, None, 1000, CONFIG) > 0


def test_the_reason_reads_as_a_sentence(live):
    [gap] = _gaps(_many("e", 7, {"theft": ENABLER}) + [_card("p", {"theft": PAYOFF})], live, "Theft")
    assert suggest.title(gap, CONFIG) == "Add more cards that reward using opponents' cards"
    assert suggest.reason(gap, CONFIG) == "The deck has only 1, for 7 cards that take opponents' cards, or sacrifice them."
    assert gap.balance == pytest.approx(3 / 7)
    [gap] = _gaps(_many("p", 4, {"theft": PAYOFF}) + [_card("e", {"theft": ENABLER})], live, "Theft")
    assert suggest.title(gap, CONFIG) == "Add more cards that take opponents' cards, or sacrifice them"
    assert suggest.reason(gap, CONFIG) == "The deck has 1. Its 4 cards that reward using opponents' cards could use about 8."
    assert gap.balance == pytest.approx(1 / 8)


def test_keywords_made_for_one_deck_get_general_wording():
    def words(keyword, name):
        return suggest.gap_words(suggest.Gap(keyword, name, name, PAYOFF, (), (), frozenset(), 0.5), CONFIG)

    assert words(f"{suggest.typal.KEYWORD_PREFIX}demon", "Demon typal") == ("Demon cards", "cards that reward Demon cards")
    assert words("ai_island", "Island count") == ('cards that feed "Island count"', 'payoffs for "Island count"')


class _NoCombos:
    """A connection that knows one two-card combo piece."""

    def __init__(self, *ids):
        self.ids = ids

    def execute(self, *_args):
        return self

    def fetchall(self):
        return [(i,) for i in self.ids]


def test_the_bracket_guard():
    settings = suggest.AnalysisSettings(extra_turn_threshold=2)
    changer, combo, plain = _card("gc", {}), _card("combo", {}), _card("plain", {})
    changer.game_changer = True
    deck = [_card("a", {})]
    allowed = suggest.bracket_guard(_NoCombos("combo"), deck, [], None, settings)
    assert [allowed(c) for c in (plain, changer, combo)] == [True, False, False]
    allowed = suggest.bracket_guard(_NoCombos("combo"), deck, [], 3, settings)
    assert [allowed(c) for c in (plain, changer, combo)] == [True, True, False]


def test_the_shipped_settings_name_real_keywords(live):
    ids = set(live.keyword_ids())
    for keyword, others in CONFIG["ignore_payoffs"].items():
        assert {keyword, *others} <= ids
    assert set(CONFIG["gap_words"]) | set(CONFIG["job_minimums"]) | set(CONFIG["job_words"]) <= ids
    assert set(CONFIG["job_words"]) <= set(suggest.job_minimums(CONFIG))
    categories = CONFIG["categories"]
    assert len({c["id"] for c in categories}) == len(categories)
    assert {k for c in categories for k in c.get("keywords", ())} <= ids


def test_the_endpoint_offers_only_legal_cards_in_colour_outside_the_deck():
    from fastapi.testclient import TestClient

    from analysis.tests.test_app import app, korvold_request
    from mtg_common import db as mtg_db

    client = TestClient(app)
    assert client.get("/analysis/999999998/suggestions/engine").status_code == 404
    request = korvold_request(deck_version_id=202)
    assert client.post("/analyse", json=request.model_dump(mode="json")).status_code == 200
    response = client.get("/analysis/202/suggestions/engine")
    assert response.status_code == 200, response.text
    in_deck = {c.oracle_id for c in request.cards}
    body = response.json()
    found = [c["oracle_id"] for g in body["gaps"] for c in g["cards"]]
    assert len(found) == len(set(found))
    assert body["categories"]
    for category in body["categories"]:
        assert all(category["id"] in c["categories"] for c in category["cards"])
        themed = [bool(c["themes"]) for c in category["cards"]]
        assert themed == sorted(themed, reverse=True)
        found += [c["oracle_id"] for c in category["cards"]]
    assert not in_deck & set(found)
    with mtg_db.connect(mtg_db.test_database_url()) as conn:
        rows = conn.execute("SELECT legal_commander, color_identity FROM card.cards WHERE oracle_id = ANY(%s)", (found,)).fetchall()
    assert all(legal and set(colours) <= {"B", "R", "G"} for legal, colours in rows)
