"""The agent loop with a scripted fake AI: the limits, Stop, the answer format, and what the AI is told."""

from __future__ import annotations

import subprocess
import sys

import pytest
from pydantic_ai.models.function import FunctionModel

from llm.agent import context, gate, loop
from llm.agent.context import Turn
from llm.tests.chat_fakes import DATA, DECK_ID, final, make_run, scripted

MANA = ("get_deck_report", {"section": "mana"})


@pytest.fixture
def full(conn_factory):
    return make_run("full", conn_factory)[0]


def test_an_answer_after_lookups(full):
    model, seen = scripted([MANA, ("get_cards", {"names": ["Decimate"]})],
                           final("Cut one.", [{"name": "Decimate", "role": "cut", "reason": "Slow."}]))
    tokens = []
    answer = loop.ask(full, "What should I cut?", [], model, tokens.append)
    assert answer.text == "Cut one." and answer.cards[0].role == "cut"
    assert [s["outcome"] for s in full.steps] == ["ok", "ok"] and tokens == [loop.Tokens(1000, 100, 50)] * 2
    assert len(seen[0][0]) == 11


def test_no_deck_or_version_number_reaches_the_ai(full):
    model, seen = scripted([MANA, ("search_cards", {"job": "ramp"}), ("try_changes", {"add": [], "cut": ["Decimate"]})], final())
    loop.ask(full, "Hi", [], model)
    for _, sent in seen:
        assert "Test deck" in sent and str(full.scope.deck_version_id) not in sent
        assert str(DECK_ID) not in sent and "hash-of-the-list" not in sent


def test_the_last_ai_call_has_no_tools(full):
    model, seen = scripted([MANA])
    assert loop.ask(full, "Hi", [], model).text == "Final."
    assert len(seen) == full.limits.ai_calls and seen[-1][0] == [] and seen[-2][0]


def test_too_many_tool_calls(full):
    model, seen = scripted([MANA] * 15)
    assert loop.ask(full, "Hi", [], model).text == "Final."
    assert len(full.steps) == full.limits.tool_calls and seen[1][0] == [] and seen[1][1].count("limit_reached") == 5


def test_tools_go_at_the_token_ceiling(full):
    model, seen = scripted([MANA], tokens=35_000)
    assert loop.ask(full, "Hi", [], model).text == "Final."
    assert [bool(tools) for tools, _ in seen] == [True, True, False]


def test_what_the_sdk_adds_when_tools_are_taken_away(full):
    """Harmless today. If this fails after an SDK upgrade, read what it now tells the AI."""
    model, seen = scripted([MANA] * 10)
    loop.ask(full, "Hi", [], model)
    assert "no longer available" in seen[1][1]


def test_a_broken_answer_is_sent_back_once(full):
    model, seen = scripted("Not JSON", final("Fixed."))
    assert loop.ask(full, "Hi", [], model).text == "Fixed." and len(seen) == 2
    model, seen = scripted('{"text": "No cards field"}')
    with pytest.raises(loop.ChatFailed, match="could not be read"):
        loop.ask(full, "Hi", [], model)
    assert len(seen) == 2


def test_tool_mistakes_do_not_fail_the_message(full):
    model, _ = scripted([("get_deck_report", {"section": "nope"})], [("get_cards", {})], [("no_such_tool", {})], final())
    assert loop.ask(full, "Hi", [], model).text == "Done."
    assert [s["outcome"] for s in full.steps] == ["bad_input", "bad_input"]


@pytest.mark.parametrize("after,calls", [(0, 0), (1, 1)])
def test_stop(conn_factory, after, calls):
    seen: list = []
    run, _ = make_run("full", conn_factory, stopped=lambda: len(seen) >= after)
    model, seen_by_ai = scripted([MANA])
    inner = model.function

    def counted(messages, info):
        seen.append(1)
        return inner(messages, info)
    with pytest.raises(gate.Stopped):
        loop.ask(run, "Hi", [], FunctionModel(counted, profile=model.profile))
    assert len(seen_by_ai) == calls and run.steps == []


def test_a_slow_ai_ends_at_the_deadline(conn_factory):
    import asyncio

    async def slow(messages, info):
        await asyncio.sleep(5)
    run, _ = make_run("full", conn_factory, limit={"message_seconds": 0.1})
    with pytest.raises(loop.ChatFailed, match="too long"):
        loop.ask(run, "Hi", [], FunctionModel(slow, profile={"supports_json_schema_output": True}))


def test_the_providers_words_stay_out_of_the_message(full):
    def broken(messages, info):
        raise RuntimeError("401 key sk-123")
    with pytest.raises(loop.ChatFailed) as e:
        loop.ask(full, "Hi", [], FunctionModel(broken, profile={"supports_json_schema_output": True}))
    assert "sk-123" not in str(e.value) and "sk-123" in e.value.detail


def test_steps_are_reported_as_they_happen(conn_factory):
    states = []
    run, _ = make_run("full", conn_factory, on_step=lambda steps: states.append(steps[-1]["outcome"]))
    loop.ask(run, "Hi", [], scripted([MANA], final())[0])
    assert states == ["running", "ok"]


# ---- what the AI is told -----------------------------------------------------------------------------------------

def test_brief_of_a_full_deck(full):
    text = context.brief(full)
    assert "This deck is full" in text and "Colours: " in text and "target: 3" in text
    basics = [c for c in full.in_deck.values() if c.type_line.startswith("Basic")]
    assert basics and text.count("\n- ") == len(full.in_deck) - len(full.commanders) - len(basics) + 1
    assert "- Basic lands: " + ", ".join(f"{c.qty} {c.name}" for c in sorted(basics, key=lambda c: c.name)) in text
    land = next(c for c in full.in_deck.values() if "Land" in c.type_line and c not in basics and c.qty == 1)
    spell = next(c for c in full.in_deck.values() if c.group.value == "Instant" and c.qty == 1 and c.mana_cost)
    assert f"\n- {land.name}\n" in text and f"\nInstant:\n" in text and f"\n- {spell.name} {spell.mana_cost}" in text
    typed = next(c for c in full.in_deck.values() if " — " in c.type_line and "Land" not in c.type_line)
    assert typed.type_line not in text                                    # get_deck_cards has the full type line


def test_brief_of_an_unfinished_deck(conn_factory):
    run, _ = make_run("unfinished", conn_factory)
    text = context.brief(run)
    assert "This deck is unfinished: 40 slots are open." in text and "Still short of" in text
    assert "exactly 100" not in text and "aim for" in text


def test_brief_without_a_commander(conn_factory):
    run, _ = make_run("unfinished", conn_factory)
    run.commanders, run.colours = [], None
    assert "Commander: none chosen yet" in context.brief(run) and "Colours: not known yet" in context.brief(run)


def test_trial_list_and_history_reach_the_ai(conn_factory):
    ids = [c["oracle_id"] for c in DATA["full"]["analysis"]["cards"]]
    run, _ = make_run("full", conn_factory, trial_cut=(ids[5],))
    turns = [Turn(f"Question {i}", f"Answer {i}", [{"name": "Decimate", "role": "cut"}]) for i in range(12)]
    model, seen = scripted(final())
    loop.ask(run, "And now?", turns, model)
    sent = seen[0][1]
    assert f"Cards to cut: {run.index.names[ids[5]]}." in sent and "And now?" in sent
    assert "Question 0'" in sent and "Question 11'" in sent and "Your notes on" not in sent
    assert "Answer 11\\n\\nCards to cut: Decimate." in sent


def test_prompt_names_only_real_tools_inputs_and_jobs(full):
    import re
    words = set(re.findall(r"\b[a-z]+_[a-z_]+\b", loop.PROMPT))
    inputs = {f for t in loop.TOOLS for f in t.inputs.model_json_schema()["properties"]}
    assert words <= {t.name for t in loop.TOOLS} | inputs | set(full.catalogue.jobs)
    assert loop.PROMPT_VERSION.startswith("chat-") and "**" not in loop.PROMPT


def test_the_app_starts_without_the_sdk():
    """An image without it must only lose the chat, not every AI feature."""
    code = "import sys; sys.modules['pydantic_ai'] = None; import llm.app"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0
