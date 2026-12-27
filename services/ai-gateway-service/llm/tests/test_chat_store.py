"""Conversations in the database: one question at a time, the limits, and staying on one deck."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace

import pytest

from llm.agent import limits as limits_module
from llm.agent.memory import Memory
from llm.agent.scope import Scope
from llm.agent.store import INTERRUPTED, Busy, ChatStore, LimitReached, NotFound
from mtg_common.analysis_models import Intent

LIMITS = limits_module.load()


def scope(deck=1, version=10, listed="hash-a"):
    return Scope(0, deck, version, listed, "My deck", Intent(target_bracket=3), 2, trial_add=("a",), trial_cut=("b", "c"))


@pytest.fixture
def store(db):
    return ChatStore(db)


def ask_and_finish(store, chat_id=None, deck=1, status="done", listed="hash-a", question="Why?", paid=True, **fields):
    chat_id, message_id = store.send(scope(deck, listed=listed), question, LIMITS, chat_id)
    assert store.claim().id == message_id
    if paid:
        store.record_tokens(message_id, "m", 10, 0, 5)
    assert store.finish(message_id, status, model="m", prompt_version="v", **fields)
    return chat_id, message_id


def run_sql(db, sql, *values):
    with db() as conn:
        return conn.execute(sql, values)


def test_send_claim_and_read_back(store):
    chat_id, message_id = store.send(scope(), "  What is\nthis   deck short of? " + "x" * 100, LIMITS)
    [listed] = store.chats(1)
    assert listed["title"].startswith("What is this deck short of?") and len(listed["title"]) == 80 and listed["messages"] == 1
    message = store.claim()
    assert (message.id, message.chat_id) == (message_id, chat_id) and message.scope == replace(scope(), message_id=message_id)
    assert store.claim() is None
    store.save_steps(message_id, [{"tool": "get_cards"}])
    assert store.finish(message_id, "done", model="m", prompt_version="v", answer="Ramp.", cards=[{"name": "A", "role": "add"}])
    [shown] = store.chat(1, chat_id)["messages"]
    assert shown["status"] == "done" and shown["answer"] == "Ramp." and shown["steps"] and shown["cards"][0]["name"] == "A"
    assert not {"scope", "notes", "prompt_version"} & set(shown)


def test_nothing_is_reached_from_another_deck(store):
    chat_id, _ = store.send(scope(deck=1), "Q", LIMITS)
    for call in (lambda: store.chat(2, chat_id), lambda: store.delete_chat(2, chat_id),
                 lambda: store.send(scope(deck=2), "Q", LIMITS, chat_id)):
        with pytest.raises(NotFound):
            call()
    assert store.chats(2) == [] and store.stop(2, chat_id) is False
    assert store.chat(1, chat_id)["messages"][0]["status"] == "queued"


def test_one_question_at_a_time_per_deck(store):
    chat_id, _ = store.send(scope(), "Q", LIMITS)
    for chat in (chat_id, None):
        with pytest.raises(Busy):
            store.send(scope(), "Q2", LIMITS, chat)
    assert len(store.chats(1)) == 1                    # the refused one left no empty conversation
    store.send(scope(deck=2), "Q", LIMITS)


def test_the_database_itself_refuses_a_second_question(db, store):
    import psycopg
    chat_id, _ = store.send(scope(), "Q", LIMITS)
    with pytest.raises(psycopg.errors.UniqueViolation):
        run_sql(db, "INSERT INTO llm.chat_messages (chat_id, deck_id, deck_version_id, scope, question) VALUES (%s, 1, 1, '{}', 'x')", chat_id)


def test_the_limit_holds_when_many_send_at_once(store):
    small = replace(LIMITS, daily_messages=3)

    def send(deck):
        try:
            return bool(store.send(scope(deck=deck), "Q", small))
        except LimitReached as e:
            return e.period
    with ThreadPoolExecutor(8) as pool:
        results = list(pool.map(send, range(1, 9)))
    assert results.count(True) == 3 and results.count("day") == 5


def test_what_counts_as_a_message(db, store):
    chat_id, first = ask_and_finish(store)
    ask_and_finish(store, chat_id, status="failed", error="x", paid=False)    # no AI call was made: free
    assert store.used() == (1, 1)
    store.record_tokens(first, "m", 10, 0, 5)                                 # a second call of the same message
    assert store.used() == (1, 1)
    store.send(scope(), "Q", LIMITS, chat_id)
    assert store.used() == (2, 2)                                             # waiting counts
    store.stop(1, chat_id)
    store.delete_chat(1, chat_id)
    assert store.used() == (1, 1)                                             # deleting gives nothing back
    run_sql(db, "UPDATE llm.usage SET at = date_trunc('month', now() AT TIME ZONE 'UTC') AT TIME ZONE 'UTC' - interval '1 second'")
    assert store.used() == (0, 0)


def test_the_month_limit(store):
    ask_and_finish(store)
    with pytest.raises(LimitReached) as e:
        store.send(scope(), "Q", replace(LIMITS, monthly_messages=1))
    assert e.value.period == "month"


def test_other_ai_use_does_not_count(db, store):
    run_sql(db, "INSERT INTO llm.usage (purpose, model) VALUES ('deep', 'm')")
    assert store.used() == (0, 0)


def test_stop(store):
    chat_id, waiting = store.send(scope(), "Q", LIMITS)
    assert store.stop(1, chat_id) and store.claim() is None
    assert store.chat(1, chat_id)["messages"][0]["status"] == "stopped" and store.stop(1, chat_id) is False
    _, running = store.send(scope(), "Q", LIMITS, chat_id)
    store.claim()
    assert store.should_stop(running) is False
    assert store.stop(1, chat_id) and store.should_stop(running) is True
    assert store.finish(running, "stopped", model="m", prompt_version="v")


def test_a_deleted_conversation_ends_the_run_and_saves_nothing(store):
    chat_id, message_id = store.send(scope(), "Q", LIMITS)
    store.claim()
    store.delete_chat(1, chat_id)
    assert store.should_stop(message_id) is True
    store.save_steps(message_id, [{}])
    assert store.finish(message_id, "done", model="m", prompt_version="v", answer="Late") is False
    store.record_tokens(message_id, "m", 1, 0, 1)
    assert store.used()[0] == 1


def test_deleting_decks(store):
    for deck in (1, 2, 3):
        ask_and_finish(store, deck=deck)
    assert store.delete_decks([1, 3, 99]) == 2 and store.chats(1) == [] and len(store.chats(2)) == 1


def test_history_holds_the_finished_turns_of_this_conversation(store):
    chat_id, _ = ask_and_finish(store, question="Q0", answer="A", cards=[{"name": "X", "role": "cut"}])
    ask_and_finish(store, chat_id, question="Failed one", status="failed", error="x")
    ask_and_finish(store, question="Other conversation", answer="A")
    ask_and_finish(store, chat_id, question="Q1", answer="A")
    store.send(scope(), "Now", LIMITS, chat_id)
    memory, turns, changes = store.history(store.claim(), LIMITS)
    assert memory is None and [t.question for t in turns] == ["Q0", "Q1"] and turns[0].cards[0]["name"] == "X" and changes == []


def state(**cards):
    return {"cards": {n: [n, q] for n, q in cards.items()}, "commanders": ["K"], "figures": {"cards": sum(cards.values()), "bracket": 2}}


def test_deck_changes_stay_where_they_happened(store):
    chat_id, _ = ask_and_finish(store, question="Q0", answer="A")
    for number, status in ((1, "failed"), (2, "done"), (3, "failed")):
        _, _ = store.send(scope(), f"Q{number}", LIMITS, chat_id)
        message = store.claim()
        store.save_deck_state(message, state(A=number), {"n": number})
        store.finish(message.id, status, model="m", prompt_version="v", answer="A")
    store.send(scope(), "Now", LIMITS, chat_id)
    _, turns, pending = store.history(store.claim(), LIMITS)
    # Failed questions are left out, but what they noticed is not lost.
    assert [(t.question, [c["n"] for c in t.deck_changes]) for t in turns] == [("Q0", []), ("Q2", [1, 2])]
    assert [c["n"] for c in pending] == [3] and store.deck_state(chat_id) == state(A=3)
    assert store.chat(1, chat_id)["messages"][1]["deck_change"] == {"n": 1}


NOTES = Memory(goals=["Win by turn nine"], rules=["No infinite combos"], decisions=[], open_ideas=[], understanding=[])
SMALL = replace(LIMITS, compact_at_turns=4, recent_turns=2)


def test_older_turns_are_folded_into_notes(store):
    chat_id = None
    for i in range(4):
        assert chat_id is None or store.to_compact(chat_id, SMALL) is None
        chat_id, _ = ask_and_finish(store, chat_id, question=f"Q{i}", answer="A")
    due = store.to_compact(chat_id, SMALL)
    assert [t.question for t in due.turns] == ["Q0", "Q1"] and due.memory is None
    assert store.save_memory(due, NOTES) and store.save_memory(due, NOTES) is False      # never folded twice
    ask_and_finish(store, chat_id, question="Q4", answer="A")
    assert store.to_compact(chat_id, SMALL) is None
    ask_and_finish(store, chat_id, question="Q5", answer="A")
    again = store.to_compact(chat_id, SMALL)
    assert [t.question for t in again.turns] == ["Q2", "Q3"] and again.memory == NOTES
    store.send(scope(), "Now", LIMITS, chat_id)
    memory, turns, _ = store.history(store.claim(), SMALL)
    assert memory == NOTES and [t.question for t in turns] == ["Q2", "Q3", "Q4", "Q5"]
    shown = store.chat(1, chat_id)
    assert shown["memory"]["rules"] == ["No infinite combos"] and len(shown["messages"]) == 7    # the page keeps every turn


def test_a_restart_fails_the_running_one_and_keeps_the_waiting_one(store):
    chat_id, _ = store.send(scope(deck=1), "Running", LIMITS)
    store.claim()
    store.send(scope(deck=2), "Waiting", LIMITS)
    assert store.interrupt_running() == 1
    [kept] = store.chat(1, chat_id)["messages"]
    assert (kept["status"], kept["error"], kept["question"]) == ("failed", INTERRUPTED, "Running")
    assert store.claim().question == "Waiting" and store.claim() is None


def test_stale_messages_end(db, store):
    store.send(scope(deck=1), "Stuck", LIMITS)
    store.claim()
    store.send(scope(deck=2), "Old", LIMITS)
    assert store.end_stale() == 0
    run_sql(db, "UPDATE llm.chat_messages SET started_at = started_at - interval '4 minutes', created_at = created_at - interval '11 minutes'")
    assert store.end_stale() == 2 and store.claim() is None


def test_the_service_role_can_do_all_of_it(db):
    """The tests run as the database owner; the service does not."""
    def as_service():
        conn = db()
        conn.execute("SET ROLE llm_rw")
        return conn
    store = ChatStore(as_service)
    chat_id, _ = ask_and_finish(store, answer="A")
    store.send(scope(), "Q", LIMITS, chat_id)
    assert store.stop(1, chat_id) and store.chats(1) and store.end_stale() == 0
    store.delete_chat(1, chat_id)
