"""Checking an answer: planted mistakes are caught, sent back once, and marked when they stay."""

from __future__ import annotations

import pytest
from pydantic_ai.messages import ModelResponse, TextPart
from pydantic_ai.models.function import FunctionModel

from llm.agent import check, context, loop
from llm.agent.answer import Answer
from llm.agent.names import NameCache
from llm.tests.chat_fakes import DATA, final, make_run, scripted

FULL = DATA["full"]["analysis"]["cards"]
IDS = {c["name"]: c["oracle_id"] for c in FULL}
COMMANDER = next(c["name"] for c in FULL if c["board"] == "commander")
SPELLS = [c["name"] for c in FULL if c["group"] == "Creature" and " " in c["name"] and "//" not in c["name"] and c["board"] == "main"]
SINGLE = next(c["name"] for c in FULL if " " not in c["name"] and c["board"] == "main")


@pytest.fixture
def full(conn_factory):
    return make_run("full", conn_factory)[0]


def other(conn_factory, where):
    with conn_factory() as conn:
        return conn.execute(f"SELECT name FROM card.cards WHERE NOT oracle_id = ANY(%s) AND name LIKE '%% %%' AND name NOT LIKE '%%//%%' "
                            f"AND {where} ORDER BY name LIMIT 1", (list(IDS.values()),)).fetchone()[0]


@pytest.fixture
def new(conn_factory):
    return other(conn_factory, "legal_commander AND color_identity <@ '{B,R,G}'::text[]")


def answer(text="Fine.", *cards):
    return Answer(text=text, cards=[{"name": n, "role": r, "reason": w} for n, r, w in cards])


def test_problems_by_role(full, conn_factory, new):
    blue = other(conn_factory, "legal_commander AND 'U' = ANY(color_identity)")
    cards, _, _ = check.finish(full, answer("Fine.", (SPELLS[0], "add", "x"), (blue, "add", "x"), (new, "cut", "x"),
                                            ("Zzzz Qqqq", "add", "x"), (COMMANDER, "cut", "x"), (SPELLS[1], "cut", "x")))
    assert [c["problem"] for c in cards] == ["in_deck", "off_colour", "not_in_deck", "unknown", "commander", None]
    assert cards[3]["oracle_id"] is None and cards[3]["checked"] is False
    assert cards[5]["in_deck"] and cards[5]["image_uris"] and cards[5]["legal"]


def test_when_a_card_must_have_been_looked_up(full, new):
    def unread(*cards):
        return [c["name"] for c in check.finish(full, answer("Fine.", *cards))[0] if not c["checked"]]
    assert unread((SPELLS[0], "mention", None)) == []                      # in the deck and nothing said about it
    assert unread((SPELLS[0], "keep", "Good."), (new, "mention", None), (SINGLE, "cut", "Slow.")) == [SPELLS[0], new, SINGLE]
    full.texts_given |= {IDS[SPELLS[0]], IDS[SINGLE], full.index.find(new)}
    assert unread((SPELLS[0], "keep", "Good."), (new, "add", "Good."), (SINGLE, "cut", "Slow.")) == []


def test_a_card_only_named_in_the_text_is_added_as_a_mention(full, new):
    cards, _, _ = check.finish(full, answer(f"{SPELLS[0]}'s trigger beats {new}, and {SPELLS[0]} is cheap.", (SPELLS[1], "keep", "x")))
    assert [(c["name"], c["role"]) for c in cards] == [(SPELLS[1], "keep"), (SPELLS[0], "mention"), (new, "mention")]
    assert not cards[2]["checked"]


def test_ordinary_words_are_not_cards(full):
    full.index._ids.update({"the best": "x", "card draw": "y"})
    assert check.names_in_text(full, "The best card draw is here. Card draw wins.") == []


def test_the_same_card_twice_counts_once(full):
    cards, _, _ = check.finish(full, answer("Fine.", (SPELLS[0], "cut", "x"), (SPELLS[0].upper(), "keep", "y")))
    assert [c["role"] for c in cards] == ["cut"]


def test_notes_on_figures_and_style(full):
    full.given.append('{"power":7.6}')
    _, notes, _ = check.finish(full, answer("# Plan\nSwap it. Power is 7.6, not 47.3. Let me know. get_cards", (SPELLS[0], "cut", None)))
    text = " | ".join(n["text"] for n in notes)
    for part in ("swaps", "heading", "closing", "names a tool", "no reason", "47.3"):
        assert part in text
    assert "7.6" not in text


def test_changes_say_whether_they_match_the_answer(full, new):
    full.changes = {"add": [{"oracle_id": full.index.find(new), "name": new}], "cut": [], "before": {}, "after": {}}
    assert check.finish(full, answer("Fine.", (new, "add", "x")))[2]["matches_answer"] is True
    assert check.finish(full, answer("Fine.", (new, "add", "x"), (SPELLS[0], "cut", "x")))[2]["matches_answer"] is False


# ---- sending it back ---------------------------------------------------------------------------------------------

def card(name, role="keep", reason="Good."):
    return {"name": name, "role": role, "reason": reason}


def test_an_unread_card_is_sent_back_once_with_its_text(full):
    model, seen = scripted(final("First.", [card(SPELLS[0])]), final("Second.", [card(SPELLS[0])]))
    result = loop.ask(full, "Hi", [], model)
    text = full.cards.details([IDS[SPELLS[0]]])[IDS[SPELLS[0]]]["text"]
    line = max(text.splitlines(), key=len)[:25]
    assert result.text == "Second." and len(seen) == 2 and line in seen[1][1] and line not in seen[0][1]
    assert check.finish(full, result)[0][0]["checked"]


def test_a_mistake_that_stays_is_kept_and_marked(full):
    model, seen = scripted(final("Add it.", [card("Zzzz Qqqq", "add")]))
    result = loop.ask(full, "Hi", [], model)
    assert len(seen) == 2 and "no card has this name" in seen[1][1]
    assert check.finish(full, result)[0][0]["problem"] == "unknown"


def test_a_good_answer_is_not_sent_back(full):
    model, seen = scripted([("get_cards", {"names": [SPELLS[0]]})], final("Keep it.", [card(SPELLS[0])]))
    loop.ask(full, "Hi", [], model)
    assert len(seen) == 2


def test_not_sent_back_without_an_ai_call_left(conn_factory):
    run, _ = make_run("full", conn_factory, limit={"ai_calls": 1})
    model, seen = scripted(final("Keep it.", [card(SPELLS[0])]))
    assert loop.ask(run, "Hi", [], model).text == "Keep it." and len(seen) == 1
    assert not check.finish(run, loop.Answer(text="x", cards=[card(SPELLS[0])]))[0][0]["checked"]


@pytest.mark.parametrize("order", ["check first", "format first"])
def test_the_check_and_the_format_each_have_their_own_try(full, order):
    unread, broken, good = final("Unread.", [card(SPELLS[0])]), "Not JSON", final("Good.", [card(SPELLS[0])])
    model, seen = scripted(*([unread, broken, good] if order == "check first" else [broken, unread, good]))
    assert loop.ask(full, "Hi", [], model).text == "Good." and len(seen) == 3


@pytest.mark.parametrize("then", ["breaks", "fails"])
def test_the_first_answer_is_kept_when_the_correction_fails(full, then):
    calls = []

    def reply(messages, info):
        calls.append(1)
        if len(calls) == 1:
            return ModelResponse(parts=[TextPart(final("First.", [card(SPELLS[0])]))])
        if then == "fails":
            raise RuntimeError("provider down")
        return ModelResponse(parts=[TextPart("Not JSON")])
    model = FunctionModel(reply, profile={"supports_json_schema_output": True})
    assert loop.ask(full, "Hi", [], model).text == "First."


def test_a_check_that_fails_keeps_the_answer(full, monkeypatch):
    monkeypatch.setattr(check, "correction", lambda *a: 1 / 0)
    assert loop.ask(full, "Hi", [], scripted(final("Kept.", [card(SPELLS[0])]))[0]).text == "Kept."


# ---- cards only from searches ------------------------------------------------------------------------------------

SEARCHED = DATA["full"]["search"]["cards"][0]["name"]


def two_new(conn_factory):
    with conn_factory() as conn:
        return [r[0] for r in conn.execute(
            "SELECT name FROM card.cards WHERE NOT oracle_id = ANY(%s) AND name LIKE '%% %%' AND name NOT LIKE '%%//%%' "
            "AND legal_commander AND color_identity <@ '{B,R,G}'::text[] AND NOT oracle_id = ANY(%s) ORDER BY name LIMIT 2",
            (list(IDS.values()), [c["oracle_id"] for c in DATA["full"]["search"]["cards"]])).fetchall()]


def test_a_card_from_outside_the_deck_that_no_tool_gave_is_not_found(full, new):
    cards, notes, _ = check.finish(full, answer(f"Unlike {new}, it is cheap.", (new, "add", "x"), (SPELLS[0], "keep", "x")))
    assert [(c["problem"], c.get("found_by")) for c in cards] == [("not_found", None), (None, "deck")]
    only_named, _, _ = check.finish(full, answer(f"Unlike {new}, it is cheap.", (SPELLS[0], "keep", "x")))
    assert only_named[1]["role"] == "mention" and only_named[1]["problem"] == "not_found"
    assert {"kind": "evidence", "text": "1 cards no search found stayed"} in notes


def test_other_problems_come_before_not_found(full, conn_factory):
    blue = other(conn_factory, "legal_commander AND 'U' = ANY(color_identity)")
    assert check.finish(full, answer("Fine.", (blue, "add", "x")))[0][0]["problem"] == "off_colour"


def test_a_recalled_card_is_sent_back_without_its_text(full, new):
    model, seen = scripted(final("Add it.", [card(new, "add")]), final("Nothing fits.", []))
    result = loop.ask(full, "What should I add?", [], model)
    text = full.cards.details([full.index.find(new)])[full.index.find(new)]["text"]
    line = max(text.splitlines(), key=len)[:25]
    assert len(seen) == 2 and "no search found this card" in seen[1][1] and line not in seen[1][1]
    _, notes, _ = check.finish(full, result)
    assert {"kind": "evidence", "text": "1 cards no search found were left out"} in notes


def test_a_searched_card_passes_and_says_how_it_was_found(full):
    model, seen = scripted([("search_cards", {"job": "ramp", "max_mana_value": 3})], final("Add it.", [card(SEARCHED, "add")]))
    result = loop.ask(full, "Better ramp?", [], model)
    [found] = check.finish(full, result)[0]
    assert len(seen) == 2 and found["problem"] is None and found["checked"]
    assert found["found_by"] == "search" and found["search"] == {"job": "ramp", "max_mana_value": 3}


def test_get_cards_alone_does_not_find_a_card(full, new):
    model, seen = scripted([("get_cards", {"names": [new]})], final("Add it.", [card(new, "add")]))
    result = loop.ask(full, "Hi", [], model)
    assert len(seen) == 3 and check.finish(full, result)[0][0]["problem"] == "not_found"


def test_cards_the_owner_named_or_an_earlier_answer_found_need_no_search(full, conn_factory):
    named, earlier = two_new(conn_factory)
    turn = context.Turn("Ramp?", "Try it.", [{"name": earlier, "role": "add", "oracle_id": full.index.find(earlier), "found_by": "search"},
                                             {"name": SEARCHED, "role": "add", "oracle_id": full.index.find(SEARCHED)}])
    both = final("Both.", [card(named, "add"), card(earlier, "add"), card(SEARCHED, "add")])
    model, seen = scripted(both, both)
    result = loop.ask(full, f"Is {named} good here?", [turn], model)
    cards = check.finish(full, result)[0]
    assert [(c["found_by"] if c["problem"] is None else c["problem"]) for c in cards] == ["question", "earlier_answer", "not_found"]
    assert len(seen) == 2 and cards[0]["checked"] and cards[1]["checked"] and not cards[2]["checked"]


def test_cards_on_the_trial_list_need_no_search(conn_factory, new):
    run, _ = make_run("full", conn_factory, trial_add=(NameCache(conn_factory).get().find(new),))
    check.note_given(run, "Is it good?", [])
    assert check.finish(run, answer("Fine.", (new, "add", "x")))[0][0]["found_by"] == "question"
