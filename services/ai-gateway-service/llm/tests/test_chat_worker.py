"""The chat worker from a saved question to a saved answer, with a fake AI and a fake deck service."""

from __future__ import annotations

import copy
import dataclasses
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
import psycopg
import pytest
from pydantic_ai import models
from pydantic_ai.models.function import FunctionModel

from llm.agent import limits as limits_module
from llm.agent import loop
from llm.agent import worker as worker_module
from llm.agent.scope import Scope
from llm.agent.worker import ChatWorker, provider_for
from llm.tests.chat_fakes import DATA, FakeAnalysis, final, scripted
from mtg_common.analysis_models import Intent

LIMITS = limits_module.load()
VERSION = DATA["full"]["analysis"]["deck_version_id"]
SPELL = next(c["name"] for c in DATA["full"]["analysis"]["cards"] if c["group"] == "Creature" and c["board"] == "main")
GET = [("get_cards", {"names": [SPELL]})]
SCOPE = Scope(0, 1, VERSION, "hash", "My deck", Intent(target_bracket=3), 2)


@pytest.fixture
def make(db, settings):
    def build(model, limits=LIMITS, notes=None, **changed):
        service = FakeAnalysis("full")
        used = dataclasses.replace(settings, analysis_url="http://analysis", chat_model="test-chat-model", **changed)
        worker = ChatWorker(used, db, limits, provider=model, note_provider=notes, analysis_transport=httpx.MockTransport(service))
        return worker, service
    return build


def send(worker, question="Is it good?", chat_id=None, scope=SCOPE):
    return worker.store.send(scope, question, LIMITS, chat_id)[0]


def last(worker, chat_id):
    return worker.store.chat(1, chat_id)["messages"][-1]


def usage(db):
    with db() as conn:
        return conn.execute("SELECT purpose, model, input_tokens, output_tokens, chat_message_id FROM llm.usage ORDER BY id").fetchall()


def test_a_question_gets_its_answer(db, make):
    worker, _ = make(scripted(GET, final("Keep it.", [{"name": SPELL, "role": "keep", "reason": "It works."}]))[0])
    chat_id = send(worker)
    assert worker.process_next() is True and worker.process_next() is False
    m = last(worker, chat_id)
    assert m["status"] == "done" and m["answer"] == "Keep it." and m["model"] == "test-chat-model" and m["error"] is None
    assert m["cards"][0]["checked"] and m["cards"][0]["in_deck"] and m["steps"][0]["outcome"] == "ok"
    assert usage(db) == [("chat", "test-chat-model", 1000, 50, m["id"])] * 2


def test_the_next_question_carries_the_conversation(make):
    model, seen = scripted(final("Ramp."))
    worker, _ = make(model)
    chat_id = send(worker, "What is it short of?")
    worker.process_next()
    send(worker, "And after that?", chat_id)
    worker.process_next()
    assert "What is it short of?" in seen[1][1] and "Ramp." in seen[1][1]


def test_an_out_of_date_deck_costs_nothing(db, make):
    model, seen = scripted(final())
    worker, service = make(model)
    for problem, says in (((404, "x"), "Reload"), ((500, "x"), "could not be read"), (httpx.ConnectError("x"), "could not be read")):
        service.break_with = problem
        chat_id = send(worker)
        worker.process_next()
        assert last(worker, chat_id)["status"] == "failed" and says in last(worker, chat_id)["error"]
    assert not seen and usage(db) == [] and worker.store.used() == (0, 0)


def test_a_failed_ai_call_is_not_tried_again(make, caplog):
    calls = []

    def broken(messages, info):
        calls.append(1)
        raise RuntimeError("401 for test-key")
    worker, _ = make(FunctionModel(broken, profile={"supports_json_schema_output": True}))
    chat_id = send(worker, "My secret question")
    assert worker.process_next() and not worker.process_next()
    m = last(worker, chat_id)
    assert m["status"] == "failed" and "did not answer" in m["error"] and len(calls) == 1 and m["question"] == "My secret question"
    assert "[key]" in caplog.text and "test-key" not in caplog.text and "My secret" not in caplog.text


def test_tokens_are_logged_even_when_a_later_call_fails(db, make):
    calls = []
    inner = scripted(GET)[0].function

    def second_fails(messages, info):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("down")
        return inner(messages, info)
    worker, _ = make(FunctionModel(second_fails, profile={"supports_json_schema_output": True}))
    send(worker)
    worker.process_next()
    assert len(usage(db)) == 1 and worker.store.used() == (1, 1)


def test_stop_and_delete_during_a_message(db, make):
    for action in ("stop", "delete_chat"):
        holder: dict = {}
        inner = scripted(GET)[0].function

        def reply(messages, info, action=action, holder=holder):
            getattr(holder["worker"].store, action)(1, holder["chat"])
            holder["calls"] = holder.get("calls", 0) + 1
            return inner(messages, info)
        worker, _ = make(FunctionModel(reply, profile={"supports_json_schema_output": True}))
        holder.update(worker=worker, chat=send(worker))
        worker.process_next()
        assert holder["calls"] == 1
        if action == "stop":
            m = last(worker, holder["chat"])
            assert m["status"] == "stopped" and m["steps"] == [] and m["error"] is None
        else:
            assert holder["chat"] not in [c["id"] for c in worker.store.chats(1)]
        assert len(usage(db)) == (1 if action == "stop" else 2)      # the call that was made is still logged


def test_a_message_cut_off_at_the_deadline_still_counts(db, make):
    import asyncio

    async def slow(messages, info):
        await asyncio.sleep(5)
    worker, _ = make(FunctionModel(slow, profile={"supports_json_schema_output": True}),
                     dataclasses.replace(LIMITS, message_seconds=0.2))
    chat_id = send(worker)
    worker.process_next()
    assert "too long" in last(worker, chat_id)["error"] and usage(db)[0][2:4] == (0, 0) and worker.store.used() == (1, 1)


def test_a_paid_answer_survives_a_short_database_problem(make, monkeypatch):
    monkeypatch.setattr(worker_module, "SAVE_WAITS", (0, 0, 0))
    worker, _ = make(scripted(GET, final("Kept."))[0])
    chat_id = send(worker)
    real, tries = worker.store.finish, []

    def flaky(*args, **fields):
        tries.append(1)
        if len(tries) < 3:
            raise psycopg.OperationalError("gone")
        return real(*args, **fields)

    def broken(*args):
        raise psycopg.OperationalError("gone")
    monkeypatch.setattr(worker.store, "finish", flaky)
    monkeypatch.setattr(worker.store, "save_steps", broken)
    worker.process_next()
    assert last(worker, chat_id)["answer"] == "Kept."


def test_the_thread_after_a_restart(make):
    """What was running is not run again; what was waiting is."""
    model, seen = scripted(final("Done."))
    worker, _ = make(model)
    interrupted = send(worker, "Was running")
    worker.store.claim()
    waiting = worker.store.send(dataclasses.replace(SCOPE, deck_id=2), "Was waiting", LIMITS)[0]
    stop = threading.Event()
    thread = threading.Thread(target=worker.run_forever, args=(stop,), daemon=True)
    thread.start()
    until = time.monotonic() + 10
    while worker.store.chat(2, waiting)["messages"][0]["status"] != "done" and time.monotonic() < until:
        time.sleep(0.05)
    stop.set()
    thread.join(5)
    assert worker.store.chat(2, waiting)["messages"][0]["answer"] == "Done." and not thread.is_alive()
    assert last(worker, interrupted)["status"] == "failed" and len(seen) == 1 and "Was waiting" in seen[0][1]


# ---- the deck changes, and memory --------------------------------------------------------------------------------

def change_list(service, remove=(), rename_bracket=None):
    """Give the fake service another list, as after an import."""
    data = copy.deepcopy(service.data)
    data["analysis"]["cards"] = [c for c in data["analysis"]["cards"] if c["name"] not in remove]
    data["analysis"]["stats"]["total_cards"] -= len(remove)
    if rename_bracket:
        data["analysis"]["bracket"]["estimate"] = rename_bracket
    service.data = data


def test_a_changed_list_is_noted_once_in_the_conversation(make):
    model, seen = scripted(final("Fine."))
    worker, service = make(model)
    chat_id = send(worker, "First")
    worker.process_next()
    send(worker, "Same list", chat_id)
    worker.process_next()
    change_list(service, remove=[SPELL])
    send(worker, "After the change", chat_id)
    worker.process_next()
    send(worker, "Later", chat_id)
    worker.process_next()
    shown = [m["deck_change"] for m in worker.store.chat(1, chat_id)["messages"]]
    assert [bool(c) for c in shown] == [False, False, True, False]
    assert [c["name"] for c in shown[2]["removed"]] == [SPELL] and shown[2]["added"] == []
    note = f"Removed: {SPELL}. Figures: cards 100 to 99"
    assert note not in seen[1][1] and note in seen[2][1]
    # Later it stays in its place, before the question that met it.
    assert seen[3][1].count(note) == 1 and seen[3][1].index("Same list") < seen[3][1].index(note) < seen[3][1].index("After the change")


def test_new_figures_for_the_same_list_are_not_a_change(make):
    worker, service = make(scripted(final("Fine."))[0])
    chat_id = send(worker)
    worker.process_next()
    change_list(service, rename_bracket=4)
    send(worker, "Again", chat_id)
    worker.process_next()
    assert last(worker, chat_id)["deck_change"] is None


NOTES = {"goals": [], "rules": ["No infinite combos"], "decisions": ["Keeps it"], "open_ideas": [], "understanding": []}
SMALL = dataclasses.replace(LIMITS, compact_at_turns=3, recent_turns=1)


def talk(worker, count, chat_id=None):
    for i in range(count):
        chat_id = send(worker, f"Question {i}", chat_id)
        worker.process_next()
    return chat_id


def test_older_turns_become_notes_that_the_ai_gets(db, make):
    model, seen = scripted(final("Fine.", [{"name": "Zzzz Qqqq", "role": "mention", "reason": "A reason."}]))
    notes, notes_seen = scripted(json.dumps(NOTES))
    worker, _ = make(model, SMALL, notes=notes)
    chat_id = talk(worker, 3)
    assert len(notes_seen) == 1 and "Question 0" in notes_seen[0][1] and "Question 1" in notes_seen[0][1]
    assert "Question 2" not in notes_seen[0][1] and "Zzzz Qqqq: A reason." in notes_seen[0][1]
    send(worker, "Now", chat_id)
    worker.process_next()
    sent = seen[-1][1]
    assert "No infinite combos" in sent and "Question 2" in sent and "Question 0" not in sent
    rows = usage(db)
    assert [r[4] for r in rows if r[1] == "test-summary-model"] == [worker.store.chat(1, chat_id)["messages"][2]["id"]]
    assert worker.store.used() == (4, 4)                     # making notes is not a message


@pytest.mark.parametrize("problem", ["down", "broken format"])
def test_failed_notes_lose_nothing(make, problem):
    def reply(messages, info):
        if problem == "down":
            raise RuntimeError("down")
        return scripted("Not JSON")[0].function(messages, info)
    model, seen = scripted(final("Fine."))
    worker, _ = make(model, SMALL, notes=FunctionModel(reply, profile={"supports_json_schema_output": True}))
    chat_id = talk(worker, 4)
    assert all(m["status"] == "done" for m in worker.store.chat(1, chat_id)["messages"])
    assert "Question 0" in seen[-1][1] and worker.store.chat(1, chat_id)["memory"] is None
    worker._note_provider = scripted(json.dumps(NOTES))[0]
    talk(worker, 1, chat_id)
    assert worker.store.chat(1, chat_id)["memory"] == NOTES


# ---- real requests, to a fake OpenAI server on this machine ------------------------------------------------------

@pytest.fixture
def server(monkeypatch):
    """Answers POST /responses. `delay` makes it slow, `status` makes it refuse."""
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            state["requests"].append((dict(self.headers), json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            time.sleep(state["delay"])
            body = {"id": "r", "object": "response", "created_at": 1, "model": "m", "status": "completed", "error": None,
                    "incomplete_details": None, "instructions": None, "metadata": {}, "parallel_tool_calls": True,
                    "temperature": 1, "top_p": 1, "tool_choice": "auto", "tools": [],
                    "usage": {"input_tokens": 900, "output_tokens": 40, "total_tokens": 940,
                              "input_tokens_details": {"cached_tokens": 300}, "output_tokens_details": {"reasoning_tokens": 0}},
                    "output": [{"type": "message", "id": "m1", "role": "assistant", "status": "completed",
                                "content": [{"type": "output_text", "text": final("From the server."), "annotations": []}]}]}
            data = json.dumps(body if state["status"] == 200 else {"error": {"message": "bad key test-key"}}).encode()
            try:
                self.send_response(state["status"])
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:      # the client gave up
                pass

        def log_message(self, *args):
            pass
    state = {"requests": [], "delay": 0, "status": 200}
    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    state["url"] = f"http://127.0.0.1:{http.server_port}"
    monkeypatch.setattr(models, "ALLOW_MODEL_REQUESTS", True)      # this machine only: the address is the one above
    yield state
    http.shutdown()


def real(make, server, settings, **limit):
    used = dataclasses.replace(settings, base_url=server["url"], chat_model="test-chat-model", reasoning_effort="low")
    return make(provider_for(used, used.chat_model), dataclasses.replace(LIMITS, **limit))[0]


def test_what_is_sent_to_the_provider(db, make, server, settings):
    worker = real(make, server, settings)
    chat_id = send(worker)
    worker.process_next()
    assert last(worker, chat_id)["answer"] == "From the server."
    [(_, sent)] = server["requests"]
    assert sent["store"] is False and sent["model"] == "test-chat-model" and sent["max_output_tokens"] == LIMITS.output_tokens
    assert sent["text"]["format"]["strict"] is True and len(sent["tools"]) == 10 and sent["reasoning"]["effort"] == "low"
    assert str(VERSION) not in json.dumps(sent) and usage(db)[0][2:4] == (900, 40)


@pytest.mark.parametrize("status", [401, 429, 500])
def test_a_refusal_is_not_repeated(make, server, settings, status, caplog):
    server["status"] = status
    worker = real(make, server, settings)
    chat_id = send(worker)
    worker.process_next()
    assert last(worker, chat_id)["status"] == "failed" and len(server["requests"]) == 1
    assert "test-key" not in caplog.text + last(worker, chat_id)["error"]


def test_a_slow_provider(db, make, server, settings):
    server["delay"] = 1
    worker = real(make, server, settings, message_seconds=0.3)
    chat_id = send(worker)
    worker.process_next()
    assert "too long" in last(worker, chat_id)["error"] and len(usage(db)) == 1 and len(server["requests"]) == 1


def test_notes_through_the_real_client(make, server, settings, monkeypatch):
    monkeypatch.setattr(sys.modules[__name__], "final", lambda text: json.dumps(NOTES))
    from llm.agent.context import Turn
    provider = provider_for(dataclasses.replace(settings, base_url=server["url"]), "notes-model")
    tokens = []
    assert loop.take_notes(None, [Turn("Q", "A")], provider, tokens.append).rules == ["No infinite combos"]
    [(_, sent)] = server["requests"]
    assert sent["store"] is False and sent["model"] == "notes-model" and not sent.get("tools") and len(tokens) == 1
