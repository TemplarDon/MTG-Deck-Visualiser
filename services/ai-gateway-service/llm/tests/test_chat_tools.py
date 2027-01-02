"""The chat's eleven tools: good, bad and missing input, a full and an unfinished deck, and staying on one deck."""

from __future__ import annotations

import asyncio
import json
import time

import httpx
import pytest

from llm.agent import catalogue, gate
from llm.agent.names import CardIndex, NameCache
from llm.agent.tools import TOOLS, cards as card_tools
from llm.tests.chat_fakes import DATA, DECK_ID, make_run

BY_NAME = {t.name: t for t in TOOLS}
FULL = DATA["full"]["analysis"]
SPELL = next(c["name"] for c in FULL["cards"] if c["group"] == "Creature" and c["board"] == "main")
COMMANDER = next(c["name"] for c in FULL["cards"] if c["board"] == "commander")


@pytest.fixture
def full(conn_factory):
    return make_run("full", conn_factory)


@pytest.fixture
def unfinished(conn_factory):
    return make_run("unfinished", conn_factory)


def call(run, tool, /, **args):
    return json.loads(asyncio.run(gate.run_tool(run, BY_NAME[tool], args)))


def outside(conn_factory, deck, where):
    """Names of cards that are not in the deck."""
    ids = [c["oracle_id"] for c in DATA[deck]["analysis"]["cards"]]
    with conn_factory() as conn:
        return [r[0] for r in conn.execute(
            f"SELECT name FROM card.cards WHERE NOT oracle_id = ANY(%s) AND {where} ORDER BY name LIMIT 5", (ids,))]


FITS = "legal_commander AND color_identity <@ '{B,R,G}'::text[]"


# ---- every tool -------------------------------------------------------------------------------------------------

def test_there_are_eleven_tools_and_none_takes_a_number_for_a_deck():
    assert sorted(BY_NAME) == ["find_cards", "find_combos", "find_similar", "find_tags", "get_card_role", "get_cards", "get_deck_cards", "get_deck_report",
                               "get_suggestions", "search_cards", "try_changes"]
    for tool in TOOLS:
        fields = tool.inputs.model_json_schema()["properties"]
        assert not [f for f in fields if any(w in f for w in ("id", "version", "deck", "chat"))], tool.name


def test_the_ai_is_sent_inputs_without_titles_or_nulls():
    for tool in TOOLS:
        sent = json.dumps(tool.schema())
        assert '"title"' not in sent and '"null"' not in sent and '"default": null' not in sent, tool.name
        full = tool.inputs.model_json_schema()
        assert tool.schema()["properties"].keys() == full["properties"].keys()
        assert tool.schema().get("required", []) == full.get("required", [])
    about = BY_NAME["find_cards"].schema()["properties"]["about"]
    assert about["type"] == "string" and about["maxLength"] == 200 and "description" in about


def test_the_jobs_named_to_the_ai_are_the_apps_jobs():
    assert set(card_tools.JOBS.split(", ")) == set(catalogue.load().jobs)


@pytest.mark.parametrize("tool", sorted(BY_NAME))
def test_no_input_reaches_another_deck(full, tool):
    run, service = full
    for extra in ({"deck_id": 57}, {"deck_version_id": 57}):
        assert call(run, tool, **extra)["error"] == "bad_input"
    assert service.requests == []


@pytest.mark.parametrize("tool,args", [
    ("search_cards", {"words": "/../../57"}), ("get_suggestions", {"kind": "add"}),
    ("try_changes", {"add": [], "cut": [SPELL]})])
def test_every_request_is_for_this_deck_version(full, tool, args):
    run, service = full
    call(run, tool, **args)
    assert service.requests and all(p.startswith(f"/analysis/{FULL['deck_version_id']}/") for _, p, _ in service.requests)


@pytest.mark.parametrize("deck", ["full", "unfinished"])
def test_results_hold_no_deck_or_version_number(conn_factory, deck):
    run, _ = make_run(deck, conn_factory, limit={"tool_calls": 99})
    calls = [("get_deck_report", {"section": s}) for s in ("bracket", "power", "synergy", "themes", "health", "mana", "combos")]
    calls += [("get_suggestions", {"kind": "add"}), ("get_suggestions", {"kind": "cut"}), ("search_cards", {"job": "ramp"}),
              ("get_deck_cards", {}), ("get_card_role", {"name": COMMANDER}), ("get_cards", {"names": [COMMANDER]}),
              ("find_combos", {"names": [COMMANDER]})]
    for name, args in calls:
        result = call(run, name, **args)
        assert "error" not in result, (name, args, result)
        assert str(run.scope.deck_version_id) not in json.dumps(result) and str(DECK_ID) not in json.dumps(result)


@pytest.mark.parametrize("problem", [httpx.ConnectError("down"), (500, "secret internals"), (404, "gone")])
def test_a_broken_service_is_unavailable(full, problem):
    run, service = full
    service.break_with = problem
    result = call(run, "search_cards", job="ramp")
    assert result["error"] == "unavailable" and "secret" not in json.dumps(result)


def test_a_slow_tool_is_unavailable_and_changes_nothing_later(conn_factory, monkeypatch):
    run, service = make_run("full", conn_factory, limit={"tool_seconds": 0.05})
    monkeypatch.setattr(run.client, "suggestions", lambda: time.sleep(0.3))
    assert call(run, "get_suggestions", kind="add")["error"] == "unavailable"
    assert run.steps[-1]["outcome"] == "unavailable" and run.changes is None


# ---- search_cards, get_cards, find_combos ------------------------------------------------------------------------

def test_search_sends_the_filters_and_the_target_bracket(full):
    run, service = full
    result = call(run, "search_cards", words="sacrifice", job="Board wipes", max_mana_value=3)
    assert service.requests[0][2] == {"text": "sacrifice", "job": "board_wipes", "max_mana_value": 3, "limit": 15, "most_played_first": False,
                                      "rank_by_tags": False,
                                      "target_bracket": 3, "extra_turn_threshold": 2}
    assert result["cards"][0]["text"] and result["total"] >= len(result["cards"])
    assert {c["oracle_id"] for c in DATA["full"]["search"]["cards"]} == run.texts_given


def test_search_refusals_reach_the_ai(full):
    run, service = full
    for args in ({}, {"words": " "}, {"most_played_first": True}, {"min_mana_value": -1}, {"max_mana_value": "three"}):
        assert call(run, "search_cards", **args)["error"] == "bad_input"
    assert service.requests == []
    service.break_with = (422, "No theme has that name. Themes: Aristocrats.")
    assert "Aristocrats" in call(run, "search_cards", theme="Nope")["message"]


def test_get_cards(full, conn_factory):
    run, _ = full
    new = outside(conn_factory, "full", FITS)[0]
    off = outside(conn_factory, "full", "'U' = ANY(color_identity)")[0]
    result = call(run, "get_cards", names=[SPELL.upper(), new, off, "Zzzz Qqqq"])
    found = {c["name"]: c for c in result["cards"]}
    assert found[SPELL]["in_deck"] and not found[new]["in_deck"]
    assert found[new]["fits_deck_colours"] and not found[off]["fits_deck_colours"]
    assert result["not_found"] == [{"name": "Zzzz Qqqq", "did_you_mean": []}] and len(run.texts_given) == 3
    assert {"text", "rulings", "legal_in_commander", "game_changer", "popularity_rank", "approx_price_usd"} <= set(found[new])


def test_get_cards_bad_input(full):
    run, _ = full
    wrong = call(run, "get_cards", names=[SPELL[:-1] + "x"])
    assert wrong["error"] == "not_found" and SPELL in wrong["not_found"][0]["did_you_mean"]
    for args in ({}, {"names": []}, {"names": ["a"] * 6}, {"names": "Sol Ring"}):
        assert call(run, "get_cards", **args)["error"] == "bad_input"


def test_find_combos(conn_factory):
    with conn_factory() as conn:      # rolled back by the read below using its own data: insert and clean up here
        ids = [c["oracle_id"] for c in FULL["cards"] if c["board"] == "main"][:2]
        new, blue = (conn.execute(f"SELECT oracle_id FROM card.cards WHERE NOT oracle_id = ANY(%s) AND {w} ORDER BY name LIMIT 1",
                                  ([c["oracle_id"] for c in FULL["cards"]],)).fetchone()[0]
                     for w in (FITS, "'U' = ANY(color_identity)"))
        combos = {"t-have": ids, "t-lack": [ids[0], new], "t-blue": [ids[0], blue], "t-other": [ids[1], new]}
        for combo, pieces in combos.items():
            conn.execute("INSERT INTO card.combos (id, card_count, produces, popularity) VALUES (%s, 2, '{Infinite mana}', 999999999)", (combo,))
            for i in pieces:
                conn.execute("INSERT INTO card.combo_cards (combo_id, oracle_id) VALUES (%s, %s)", (combo, i))
    try:
        run, _ = make_run("full", conn_factory)
        name = run.index.names
        result = call(run, "find_combos", names=[name[ids[0]]])
        mine = [c for c in result["combos"] if c["makes"] == ["Infinite mana"] and len(c["in_deck"] + c["missing"]) == 2]
        assert result["combos"][0]["missing"] == [] and any(c["missing"] == [name[new]] for c in mine)
        assert name[blue] not in json.dumps(result) and result["left_out_illegal_or_off_colour"] >= 1
        both = call(run, "find_combos", names=[name[ids[0]], name[new]])
        assert both["total"] == 1 and both["combos"][0]["two_card_combo"]
        only_blue = call(run, "find_combos", names=[name[ids[0]], name[blue]])
        assert only_blue["total"] == 0 and only_blue["left_out_illegal_or_off_colour"] == 1
        assert not run.texts_given
        assert run.found[new].source == "combos" and blue not in run.found and ids[0] not in run.found
    finally:
        with conn_factory() as conn:
            conn.execute("DELETE FROM card.combos WHERE id LIKE 't-%'")


def test_find_combos_bad_input(full):
    run, _ = full
    assert call(run, "find_combos", names=["Zzzz Qqqq"])["error"] == "not_found"
    for args in ({}, {"names": []}, {"names": ["a"] * 4}):
        assert call(run, "find_combos", **args)["error"] == "bad_input"


def test_find_tags_is_the_same_for_every_deck_and_finds_no_cards(full):
    run, service = full
    result = call(run, "find_tags", words="ramp")
    assert [t["tag"] for t in result["tags"]] == ["land-ramp", "ramp"] and result["tags"][0]["about"]
    assert service.requests[0][:2] == ("GET", "/oracle-tags") and not run.found
    assert call(run, "find_tags", words="zzzz")["error"] == "not_found"
    for args in ({}, {"words": ""}, {"words": "ramp", "deck_id": 5}):
        assert call(run, "find_tags", **args)["error"] == "bad_input"


def test_search_sends_oracle_tags(full):
    run, service = full
    call(run, "search_cards", oracle_tags=[" Land-Ramp ", ""], max_mana_value=3)
    assert service.requests[0][2]["oracle_tags"] == ["land-ramp"]
    assert call(run, "search_cards", oracle_tags=["a"] * 6)["error"] == "bad_input"
    assert call(run, "search_cards", oracle_tags=[])["error"] == "bad_input"       # no filter left


# ---- find_cards ---------------------------------------------------------------------------------------------------

SEARCHED = DATA["full"]["search"]["cards"]


def _reply(cards, total=None, held=("land-ramp",)):
    """A search answer with these cards, each having the tags in `held` when the search ranks by tags."""
    def reply(body):
        tagged = body.get("rank_by_tags")
        return {"total": total or len(cards), "cards": [{**c, **({"shared_tags": list(held)} if tagged else {})} for c in cards]}
    return reply


def test_find_cards_with_about_gives_tags_cards_having_them_and_cards_with_the_words(full):
    run, service = full
    replies = iter([_reply(SEARCHED[:3]), _reply(SEARCHED[2:])])
    service.search_reply = lambda body: next(replies)(body)
    result = call(run, "find_cards", about="ramp", max_mana_value=3)
    (_, tags_path, _), (_, _, tagged), (_, _, worded) = service.requests
    assert tags_path == "/oracle-tags"
    assert (tagged["oracle_tags"], tagged["rank_by_tags"], tagged["limit"], tagged["max_mana_value"]) == (
        ["land-ramp", "ramp"], True, 10, 3)
    assert worded["text"] == "ramp" and worded["limit"] == 10 and "oracle_tags" not in worded
    assert [t["tag"] for t in result["tags"]] == ["land-ramp", "ramp"] and "find_cards" in result["next"]
    assert result["tags"][0]["about"] and "about" not in result["tags"][1]          # no description, no about
    names = [c["name"] for c in result["cards"]]
    assert names == [c["name"] for c in SEARCHED]                      # the card both searches found is there once
    assert [c["found_by"] for c in result["cards"]] == ["tags land-ramp"] * 3 + ["words"] * 2
    assert not any("text" in c for c in result["cards"]) and not run.texts_given
    first, last = run.found[SEARCHED[0]["oracle_id"]], run.found[SEARCHED[4]["oracle_id"]]
    assert (first.source, first.inputs) == ("search", {"max_mana_value": 3, "oracle_tags": ["land-ramp"]})
    assert last.inputs == {"max_mana_value": 3, "words": "ramp"}


def test_find_cards_asks_for_up_to_40_tags(full):
    run, _ = full
    asked = []
    real = run.client.oracle_tags
    run.client.oracle_tags = lambda words, limit=10: asked.append(limit) or real(words, limit)
    call(run, "find_cards", about="ramp")
    assert asked == [40]


def test_find_cards_searches_the_words_a_card_text_would_have(full):
    run, service = full
    call(run, "find_cards", about="Cast spells from your opponents' decks, please")
    assert [r[2]["text"] for r in service.requests if r[1].endswith("/search")] == ["cast spell opponent deck please"]
    service.requests.clear()
    call(run, "find_cards", about="what is it for")                  # nothing left to search by words
    assert not [r for r in service.requests if r[1].endswith("/search")]


def test_find_cards_with_words_no_tag_matches(full):
    run, service = full
    result = call(run, "find_cards", about="zzzz")
    assert result["tags"] == [] and "No tag matches" in result["next"]
    assert [r[2]["text"] for r in service.requests if r[1].endswith("/search")] == ["zzzz"]
    assert {c["found_by"] for c in result["cards"]} == {"words"}


def test_find_cards_with_tags_searches_all_of_them_most_first_with_text_for_the_first(full, monkeypatch):
    run, service = full
    monkeypatch.setattr(card_tools, "TAGGED_WITH_TEXT", 2)
    service.search_reply = _reply(SEARCHED, total=80, held=("land-ramp", "ramp"))
    result = call(run, "find_cards", tags=[" Land-Ramp ", "ramp", "ramp", ""], job="Card Advantage")
    body = service.requests[0][2]
    assert body["oracle_tags"] == ["land-ramp", "ramp"] and body["rank_by_tags"] and body["most_played_first"]
    assert body["limit"] == 25 and body["job"] == "card_advantage"
    assert result["total"] == 80 and "80 cards in all" in result["more"]
    assert ["text" in c for c in result["cards"]] == [True, True, False, False, False]
    assert set(run.texts_given) == {c["oracle_id"] for c in SEARCHED[:2]}
    assert all(c["found_by"] == "tags land-ramp, ramp" for c in result["cards"])
    e = run.found[SEARCHED[3]["oracle_id"]]
    assert e.inputs == {"job": "card_advantage", "oracle_tags": ["land-ramp", "ramp"]} and e.position == 4


def test_find_cards_bad_input(full):
    run, service = full
    for args in ({}, {"about": " "}, {"about": "ramp", "tags": ["ramp"]}, {"tags": ["a"] * 11}, {"about": "x", "deck": 1}):
        assert call(run, "find_cards", **args)["error"] == "bad_input", args
    service.break_with = (422, "No oracle tag is called zz. Close tags: land-ramp.")
    result = call(run, "find_cards", tags=["zz"])
    assert result["error"] == "bad_input" and "land-ramp" in result["message"] and not run.found


# ---- find_similar ------------------------------------------------------------------------------------------------

def _like_reply(cards, total=None, own=("theft-cast", "hate-sorcery")):
    def reply(body):
        return {"total": total or len(cards), "like_tags": list(own),
                "cards": [{**c, "shared_tags": ["theft-cast", "a", "b", "c"]} for c in cards]}
    return reply


def test_find_similar_searches_cards_like_one_in_or_out_of_the_deck(full, conn_factory, monkeypatch):
    run, service = full
    monkeypatch.setattr(card_tools, "SIMILAR_WITH_TEXT", 2)
    service.search_reply = _like_reply(SEARCHED, total=60)
    name = outside(conn_factory, "full", FITS)[0]
    result = call(run, "find_similar", card=name.upper(), max_mana_value=4)
    body = service.requests[0][2]
    assert body["like_oracle_id"] == run.index.find(name) and body["limit"] == 20 and body["max_mana_value"] == 4
    assert "rank_by_tags" in body and not body["rank_by_tags"] and "oracle_tags" not in body
    assert result["like"] == name and result["its_tags"] == ["theft-cast", "hate-sorcery"]
    assert result["total"] == 60 and "its_tags" in result["more"]
    assert [c["shares_tags"] for c in result["cards"]] == [["theft-cast", "a", "b"]] * 5
    assert not any("found_by" in c for c in result["cards"])
    assert ["text" in c for c in result["cards"]] == [True, True, False, False, False]
    assert set(run.texts_given) == {c["oracle_id"] for c in SEARCHED[:2]}
    e = run.found[SEARCHED[2]["oracle_id"]]
    assert (e.source, e.inputs, e.position) == ("search", {"max_mana_value": 4, "like_card": name}, 3)
    call(run, "find_similar", card=SPELL)                                   # a deck card works the same way
    assert service.requests[-1][2]["like_oracle_id"] == run.index.find(SPELL)


def test_find_similar_bad_input(full):
    run, service = full
    result = call(run, "find_similar", card="Nota Realcard Name")
    assert result["error"] == "not_found" and "did_you_mean" in result["not_found"][0]
    for args in ({}, {"card": ""}, {"card": SPELL, "tags": ["x"]}):
        assert call(run, "find_similar", **args)["error"] == "bad_input", args
    service.break_with = (422, f"{SPELL} has no oracle tags to compare. Search by its rules text or by tags instead.")
    result = call(run, "find_similar", card=SPELL)
    assert result["error"] == "bad_input" and "no oracle tags" in result["message"] and not run.found


# ---- where cards were found -------------------------------------------------------------------------------------

def test_a_search_records_its_cards_with_the_filters_and_the_first_source_wins(full):
    run, _ = full
    call(run, "search_cards", oracle_tags=["land-ramp"], max_mana_value=3)
    call(run, "search_cards", job="ramp")
    first = DATA["full"]["search"]["cards"]
    assert set(run.found) == {c["oracle_id"] for c in first}
    e = run.found[first[1]["oracle_id"]]
    assert (e.source, e.inputs, e.position) == ("search", {"oracle_tags": ["land-ramp"], "max_mana_value": 3}, 2)


def test_get_cards_finds_nothing(full, conn_factory):
    run, _ = full
    call(run, "get_cards", names=outside(conn_factory, "full", FITS)[:2])
    assert run.texts_given and not run.found


def test_job_counts_are_the_health_checks_counts(full):
    run, _ = full
    health = {h.id.value: len(h.oracle_ids) for h in run.analysis.health}
    assert run.catalogue.in_deck("ramp", run.analysis) == health["ramp"]
    assert run.catalogue.in_deck("card_advantage", run.analysis) == health["draw"]       # draw only, as health counts
    assert run.catalogue.in_deck("removal", run.analysis) == health["removal"]


def test_job_minimums_come_from_the_rules_files():
    minimums = catalogue.load().minimums
    assert set(minimums) == {"ramp", "card_advantage", "removal", "board_wipes"}
    assert minimums["card_advantage"][1] == {"draw"} and minimums["board_wipes"] == (2, frozenset({"wipe"}))


def test_suggestions_say_how_many_deck_cards_do_each_job(full):
    run, _ = full
    categories = call(run, "get_suggestions", kind="add")["categories"]
    assert categories["ramp"]["in_deck"] == 29 and categories["ramp"]["minimum"] == 8
    assert categories["removal"]["minimum"] == 5 and categories["board_wipes"]["minimum"] == 2
    assert "in_deck" in categories["protection"] and "minimum" not in categories["protection"]
    assert set(categories["creatures"]) == {"best_cards"}                      # not a job
    one = call(run, "get_suggestions", kind="add", category="card advantage")
    assert one["in_deck"] == 8 and one["minimum"] == 8 and one["cards"]
    assert set(call(run, "get_suggestions", kind="add", category="lands")) == {"category", "cards"}


def test_suggestions_record_what_the_ai_saw(full):
    run, _ = full
    overview = call(run, "get_suggestions", kind="add")
    shown = {n for g in overview["gaps"] for n in g["best_cards"]} | {n for c in overview["categories"].values() for n in c["best_cards"]}
    assert {run.index.names[i] for i in run.found} == shown
    assert {e.source for e in run.found.values()} == {"suggestions"}
    call(run, "get_suggestions", kind="cut")
    assert {run.index.names[i] for i in run.found} == shown


def test_cards_cut_from_a_long_result_are_not_found(conn_factory):
    run, _ = make_run("full", conn_factory, limit={"result_characters": 1500})
    result = call(run, "search_cards", job="ramp")
    assert "left_out" in result and {run.index.names[i] for i in run.found} == {c["name"] for c in result["cards"]}


# ---- the deck's own tools ----------------------------------------------------------------------------------------

def test_get_deck_cards_filters(full):
    run, _ = full
    ramp = call(run, "get_deck_cards", job="ramp", max_mana_value=2)
    assert ramp["cards"] and all("ramp" in c["jobs"] for c in ramp["cards"]) and all(c["text"] for c in ramp["cards"])
    lands = call(run, "get_deck_cards", card_type="basic land")
    assert lands["cards"] and all("Basic Land" in c["type"] for c in lands["cards"])
    theme = call(run, "get_deck_cards", theme=FULL["deck_themes"][0]["name"].lower())
    assert 0 < theme["total"] < len(FULL["cards"])
    assert call(run, "get_deck_cards", board="maybe")["total"] == sum(c["board"] == "maybe" for c in FULL["cards"])
    assert call(run, "get_deck_cards", min_mana_value=50) == {"total": 0, "cards": []}


def test_get_deck_cards_bad_input(full):
    run, _ = full
    assert "board_wipes" in call(run, "get_deck_cards", job="nope")["message"]
    assert FULL["deck_themes"][0]["name"] in call(run, "get_deck_cards", theme="nope")["message"]
    assert call(run, "get_deck_cards", board="sideboard")["error"] == "bad_input"


def test_a_long_result_drops_whole_cards_and_only_counts_what_is_left(full):
    run, _ = full
    result = call(run, "get_deck_cards")
    assert 0 < len(result["cards"]) < result["total"] and "did not fit" in result["left_out"]
    assert len(run.texts_given) == len(result["cards"])


def test_report_sections(full):
    run, _ = full
    assert call(run, "get_deck_report", section="bracket")["target"] == 3
    synergy = call(run, "get_deck_report", section="synergy")
    assert not {c["card"] for c in synergy["highest"]} & {c["card"] for c in synergy["lowest"]}
    assert any("exactly 100" in c["message"] or "100 cards" in c["message"] for c in call(run, "get_deck_report", section="health")["checks"])
    for args in ({}, {"section": "secrets"}):
        assert call(run, "get_deck_report", **args)["error"] == "bad_input"


def test_the_ai_summary_is_read_and_never_started(conn_factory):
    run, service = make_run("full", conn_factory)
    assert call(run, "get_deck_report", section="ai_summary")["error"] == "not_found" and not service.requests
    run, _ = make_run("full", conn_factory, summary=lambda: [{"title": "Plan", "text": "Sacrifice."}])
    assert call(run, "get_deck_report", section="ai_summary")["sections"][0]["text"] == "Sacrifice."


def test_get_card_role(conn_factory):
    ids = {c["name"]: c["oracle_id"] for c in FULL["cards"]}
    run, _ = make_run("full", conn_factory, notes=lambda: {ids[COMMANDER]: "The engine."})
    role = call(run, "get_card_role", name=COMMANDER)
    assert role["commander"] and role["ai_note"] == "The engine." and role["text"]
    strengths = [p["strength"] for p in role["best_partners"]]
    assert strengths and strengths == sorted(strengths, reverse=True) and COMMANDER not in [p["card"] for p in role["best_partners"]]
    assert run.texts_given == {ids[COMMANDER]}


def test_get_card_role_bad_input(full, conn_factory):
    run, _ = full
    assert "not in the deck" in call(run, "get_card_role", name=outside(conn_factory, "full", FITS)[0])["message"]
    assert call(run, "get_card_role", name="Zzzz Qqqq")["error"] == "not_found"
    assert call(run, "get_card_role")["error"] == "bad_input"


def test_get_suggestions(full):
    run, _ = full
    overview = call(run, "get_suggestions", kind="add")
    assert overview["gaps"] and "ramp" in overview["categories"]
    gap = call(run, "get_suggestions", kind="add", gap=overview["gaps"][0]["gap"])
    assert [c["name"] for c in gap["cards"]][:5] == overview["gaps"][0]["best_cards"]
    assert call(run, "get_suggestions", kind="add", category="board wipes")["category"] == "board_wipes"
    cuts = call(run, "get_suggestions", kind="cut")["cards"]
    assert cuts and all(c["reason"] for c in cuts)
    assert not run.texts_given                     # names and figures only


def test_get_suggestions_bad_input(full):
    run, _ = full
    for args in ({}, {"kind": "swap"}, {"kind": "cut", "category": "ramp"}, {"kind": "add", "gap": "a", "category": "ramp"},
                 {"kind": "add", "category": "nope"}):
        assert call(run, "get_suggestions", **args)["error"] == "bad_input"


def test_try_changes(full, conn_factory):
    run, service = full
    new = outside(conn_factory, "full", FITS)[0]
    result = call(run, "try_changes", add=[new], cut=[SPELL])
    assert result["add"] == [new] and result["cut"] == [SPELL] and result["target_bracket"] == 3
    assert "bracket_reasons" in result["after"] and "open_slots" not in result["after"]
    body = service.requests[0][2]
    assert body["add"] == [c["oracle_id"] for c in run.changes["add"]] and run.changes["add"][0]["name"] == new
    assert body["intent"]["target_bracket"] == 3
    assert run.changes["after"]["bracket"] == result["after"]["bracket"]


def test_try_changes_names_the_combos_a_card_completes(conn_factory):
    kept, cut = [c["oracle_id"] for c in FULL["cards"] if c["board"] == "main"][:2]
    with conn_factory() as conn:
        new = conn.execute(f"SELECT oracle_id FROM card.cards WHERE NOT oracle_id = ANY(%s) AND {FITS} ORDER BY name LIMIT 1",
                           ([c["oracle_id"] for c in FULL["cards"]],)).fetchone()[0]
        for combo, pieces in {"t-whole": [new, kept], "t-broken": [new, cut]}.items():
            conn.execute("INSERT INTO card.combos (id, card_count, produces, popularity) VALUES (%s, 2, '{Infinite mana}', 999999999)", (combo,))
            for i in pieces:
                conn.execute("INSERT INTO card.combo_cards (combo_id, oracle_id) VALUES (%s, %s)", (combo, i))
    try:
        run, service = make_run("full", conn_factory)
        name = run.index.names
        assert "combos_completed" not in call(run, "try_changes", add=[name[new]], cut=[name[cut]])    # the count did not go up
        what_if = json.loads(json.dumps(service.data["what_if"]))
        what_if["after"]["combos"] = what_if["before"]["combos"] + 1
        service.data = {**service.data, "what_if": what_if}
        result = call(run, "try_changes", add=[name[new]], cut=[name[cut]])
        assert result["combos_completed"] == [
            {"card": name[new], "combos": 1, "for_example": {"with": [name[kept]], "makes": ["Infinite mana"]}}]
    finally:
        with conn_factory() as conn:
            conn.execute("DELETE FROM card.combos WHERE id LIKE 't-%'")


def test_try_changes_refuses_what_the_deck_cannot_do(full, conn_factory):
    run, service = full
    new = outside(conn_factory, "full", FITS)[0]
    off = outside(conn_factory, "full", "legal_commander AND 'U' = ANY(color_identity)")[0]
    cases = [({"add": [SPELL], "cut": []}, "already in the deck"), ({"add": [off], "cut": []}, "outside the deck's colours"),
             ({"add": [], "cut": [new]}, "not in the deck"), ({"add": [], "cut": [COMMANDER]}, "commander"),
             ({"add": [new, new], "cut": []}, "only be added once"), ({"add": [], "cut": [SPELL, SPELL]}, "only 1"),
             ({"add": [], "cut": []}, "1 to 40"), ({"add": ["a"] * 41, "cut": []}, "1 to 40")]
    basic = next(c.name for c in run.in_deck.values() if c.type_line.startswith("Basic"))
    cases.append(({"add": [basic], "cut": []}, "how many lands to aim for"))
    illegal = outside(conn_factory, "full", "NOT legal_commander")
    if illegal:
        cases.append(({"add": [illegal[0]], "cut": []}, "not legal"))
    run.limits = make_run("full", conn_factory, limit={"tool_calls": 99})[0].limits
    for args, says in cases:
        result = call(run, "try_changes", **args)
        assert result["error"] == "bad_input" and says in result["message"], args
    assert call(run, "try_changes", add=["Zzzz Qqqq"], cut=[])["error"] == "not_found"
    assert call(run, "try_changes", add=[new])["error"] == "bad_input"
    assert service.requests == [] and run.changes is None


# ---- an unfinished deck ------------------------------------------------------------------------------------------

def test_unfinished_deck_reports_open_slots_and_not_a_failed_card_count(unfinished, conn_factory):
    run, _ = unfinished
    health = call(run, "get_deck_report", section="health")
    assert "40 slots are open" in health["unfinished"]
    assert health["checks"] and "exactly 100" not in json.dumps(health)
    tried = call(run, "try_changes", add=outside(conn_factory, "unfinished", FITS)[:1], cut=[])
    assert tried["before"]["open_slots"] == 40 and "exactly 100" not in json.dumps(tried)


def test_without_a_commander_no_card_is_called_off_colour(unfinished):
    run, _ = unfinished
    for card in run.analysis.cards:
        card.board = type(card.board).main
    run.analysis.stats.color_identity = []
    run.__post_init__()
    assert call(run, "get_cards", names=[SPELL])["cards"][0]["fits_deck_colours"] is None
    assert "no commander" in call(run, "search_cards", job="ramp")["note"]
    assert "error" not in call(run, "find_combos", names=[SPELL])


# ---- names -------------------------------------------------------------------------------------------------------

def test_names_faces_accents_and_order():
    index = CardIndex([("1", "Fire // Ice"), ("2", "Lórien Revealed"), ("3", "Ice"), ("4", "Urza's Saga"), ("5", "Urza's Saga")])
    assert [index.find(n) for n in ("fire", "Ice", " lorien  revealed ", "Urza\u2019s Saga", "")] == ["1", "3", "2", "4", None]
    assert index.close("Lorien Reveled") == ["Lórien Revealed"]


def test_names_are_read_again_when_the_card_data_changes(conn_factory):
    cache = NameCache(conn_factory)
    first = cache.get()
    assert cache.get() is first
    with conn_factory() as conn:
        conn.execute("INSERT INTO card.data_versions (source, loaded_at) VALUES ('chat-test', now() + interval '1 day')")
    try:
        assert cache.get() is not first
    finally:
        with conn_factory() as conn:
            conn.execute("DELETE FROM card.data_versions WHERE source = 'chat-test'")
