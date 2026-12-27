"""The chat endpoints, against the test database. Replies are checked against the generated contract models."""

from __future__ import annotations

import dataclasses
import threading
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from llm.agent import api as chat_api
from llm.agent import limits as limits_module
from llm.agent import worker as worker_module
from llm.agent.worker import ChatWorker
from llm.app import create_app
from llm.tests.chat_fakes import DATA, FakeAnalysis, final, scripted
from llm.tests.test_chat_worker import NOTES, SPELL
from mtg_common import analysis_models as contract

VERSION = DATA["full"]["analysis"]["deck_version_id"]
QUESTION = {"question": "Is it good?", "trial_add": [], "trial_cut": [], "deck_version_id": VERSION, "decklist_hash": "hash",
            "deck_name": "My deck", "intent": {"target_bracket": 3}, "extra_turn_threshold": 2}


@pytest.fixture
def on(settings):
    return dataclasses.replace(settings, analysis_url="http://analysis", chat_model="test-chat-model")


@pytest.fixture
def client(on, db):
    """The worker is not running, so questions stay queued."""
    return TestClient(create_app(settings=on, conn_factory=db))


def answer(on, db, reply=None):
    worker = ChatWorker(on, db, limits_module.load(), provider=scripted(reply or final("Keep it."))[0],
                        note_provider=scripted("{}")[0], analysis_transport=httpx.MockTransport(FakeAnalysis("full")))
    assert worker.process_next()
    return worker


def code(response):
    return response.status_code, response.json()["error"]["code"]


def test_a_question_and_its_answer_fit_the_contract(client, on, db):
    sent = client.post("/decks/1/chats", json={**QUESTION, "question": "  Is it good?  "})
    assert sent.status_code == 202
    chat = contract.Chat.model_validate(sent.json())
    assert chat.messages[0].status == "queued" and chat.messages[0].question == "Is it good?" and "answer" not in sent.json()["messages"][0]
    listed = client.get("/decks/1/chats").json()
    contract.ChatList.model_validate(listed)
    assert listed["status"] == "on" and listed["left"] == 29 and listed["chats"][0]["in_progress"] and "message" not in listed

    # An answer with every part: a lookup, tried changes, a card nobody knows, notes and a changed deck.
    calls = [("get_cards", {"names": [SPELL]}), ("try_changes", {"add": [], "cut": [SPELL]})]
    reply = final("Cut it.", [{"name": SPELL, "role": "cut", "reason": "Weak."}, {"name": "Zzzz Qqqq", "role": "mention", "reason": None}])
    worker = ChatWorker(on, db, limits_module.load(), provider=scripted(calls, reply)[0], note_provider=scripted("{}")[0],
                        analysis_transport=httpx.MockTransport(FakeAnalysis("full")))
    figures = {"cards": 99, "bracket": 2, "power": 5.0, "synergy": 50.0}
    with db() as conn:
        conn.execute("UPDATE llm.chats SET deck_state = %s, memory = %s", (chat_api_json({"cards": {}, "commanders": [], "figures": figures}),
                                                                          chat_api_json(NOTES)))
    assert worker.process_next()
    shown = client.get(f"/decks/1/chats/{chat.id}").json()
    done = contract.Chat.model_validate(shown).messages[0]
    assert done.status == "done" and done.answer == "Cut it." and [s.outcome for s in done.steps] == ["ok", "ok"]
    assert done.cards[0].role == "cut" and done.cards[1].problem == "unknown" and done.cards[1].oracle_id is None
    assert done.changes.matches_answer and done.deck_change.added and shown["memory"]["rules"] == NOTES["rules"]
    assert client.get("/decks/1/chats").json()["chats"][0]["in_progress"] is False


def chat_api_json(value):
    from psycopg.types.json import Jsonb
    return Jsonb(value)


def test_a_conversation_is_only_reached_through_its_deck(client):
    chat_id = client.post("/decks/1/chats", json=QUESTION).json()["id"]
    for call in (lambda: client.get(f"/decks/2/chats/{chat_id}"), lambda: client.delete(f"/decks/2/chats/{chat_id}"),
                 lambda: client.post(f"/decks/2/chats/{chat_id}/stop"), lambda: client.post(f"/decks/2/chats/{chat_id}/messages", json=QUESTION)):
        assert code(call()) == (404, "not_found")
    assert client.get("/decks/2/chats").json()["chats"] == []
    assert client.get(f"/decks/1/chats/{chat_id}").json()["messages"][0]["status"] == "queued"


def test_busy_stop_and_delete(client):
    chat_id = client.post("/decks/1/chats", json=QUESTION).json()["id"]
    assert code(client.post(f"/decks/1/chats/{chat_id}/messages", json=QUESTION)) == (409, "chat_busy")
    assert code(client.post("/decks/1/chats", json=QUESTION)) == (409, "chat_busy")
    assert client.post(f"/decks/1/chats/{chat_id}/stop").json()["messages"][0]["status"] == "stopped"
    assert client.post(f"/decks/1/chats/{chat_id}/stop").status_code == 200          # nothing left to stop
    assert client.post(f"/decks/1/chats/{chat_id}/messages", json=QUESTION).status_code == 202
    gone = client.delete(f"/decks/1/chats/{chat_id}")
    assert gone.status_code == 204 and gone.content == b""
    assert code(client.get(f"/decks/1/chats/{chat_id}")) == (404, "not_found")


@pytest.mark.parametrize("change", [{"question": " \n "}, {"question": "\0"}, {"question": "x" * 2001}, {"trial_add": ["x"] * 101},
                                    {"extra_turn_threshold": 0}, {"intent": {"target_bracket": 9}}])
def test_a_bad_question_is_refused(client, change):
    assert code(client.post("/decks/1/chats", json={**QUESTION, **change})) == (422, "validation_failed")
    assert client.get("/decks/1/chats").json()["chats"] == []


@pytest.mark.parametrize(("limit", "says"), [("daily_messages", "midnight"), ("monthly_messages", "month")])
def test_the_limits_in_words(on, db, monkeypatch, limit, says):
    limits = dataclasses.replace(limits_module.load(), **{limit: 1})
    monkeypatch.setattr(limits_module, "load", lambda: limits)
    client = TestClient(create_app(settings=on, conn_factory=db))
    client.post("/decks/1/chats", json=QUESTION)
    refused = client.post("/decks/2/chats", json=QUESTION)      # shared by all decks
    assert code(refused) == (429, "chat_limit") and says in refused.json()["error"]["message"]
    listed = client.get("/decks/2/chats").json()
    assert listed["left"] == 0 and says in listed["message"] and listed["status"] == "on"


def test_deleting_a_deck_deletes_its_conversations(client):
    for deck in (1, 2):
        client.post(f"/decks/{deck}/chats", json=QUESTION)
    body = {"deck_version_ids": [VERSION], "decklist_hashes": []}
    assert client.post("/purge", json=body).json()["chats_deleted"] == 0          # a hub from before the chat
    assert client.post("/purge", json={**body, "deck_ids": [1]}).json()["chats_deleted"] == 1
    assert client.get("/decks/1/chats").json()["chats"] == [] and len(client.get("/decks/2/chats").json()["chats"]) == 1


# ---- the chat is off, the rest is not ----

@pytest.mark.parametrize(("why", "says"), [("ai", "AI is off"), ("address", "ANALYSIS_URL"), ("sdk", "rebuilt"), ("tables", "database")])
def test_off_says_why_and_keeps_old_conversations(client, on, db, monkeypatch, why, says):
    chat_id = client.post("/decks/1/chats", json=QUESTION).json()["id"]
    if why == "ai":
        on = dataclasses.replace(on, missing=["LLM_API_KEY"])
    if why == "address":
        on = dataclasses.replace(on, analysis_url="")
    if why == "sdk":
        monkeypatch.setattr(chat_api, "find_spec", lambda name: None)
    if why == "tables":
        monkeypatch.setattr(chat_api.Chats, "has_tables", lambda self: False)
    off = TestClient(create_app(settings=on, conn_factory=db))
    listed = off.get("/decks/1/chats").json()
    contract.ChatList.model_validate(listed)
    assert listed["status"] == "off" and says in listed["message"] and listed["left"] == 0
    assert code(off.post("/decks/1/chats", json=QUESTION)) == (409, "chat_off")
    if why == "tables":
        assert code(off.get(f"/decks/1/chats/{chat_id}")) == (404, "not_found")
        assert off.post("/purge", json={"deck_version_ids": [], "decklist_hashes": [], "deck_ids": [1]}).json()["chats_deleted"] == 0
    else:
        assert off.get(f"/decks/1/chats/{chat_id}").status_code == 200 and len(listed["chats"]) == 1
    assert off.get("/usage").status_code == 200


def test_the_worker_waits_for_the_tables(on, db, monkeypatch):
    ready, ran, stop = [False], [], threading.Event()
    monkeypatch.setattr(chat_api, "TABLES_WAIT_SECONDS", 0.05)
    monkeypatch.setattr(chat_api.Chats, "has_tables", lambda self: ready[0])
    monkeypatch.setattr(ChatWorker, "run_forever", lambda self, stop: ran.append(1))
    chat_api.Chats(on, db).start(stop)
    time.sleep(0.3)
    assert ran == []
    ready[0] = True
    until = time.monotonic() + 5
    while not ran and time.monotonic() < until:
        time.sleep(0.02)
    stop.set()
    assert ran == [1]


def test_a_worker_that_cannot_start_turns_the_chat_off(on, db, monkeypatch):
    def broken(*args, **kwargs):
        raise RuntimeError("x")
    monkeypatch.setattr(worker_module, "ChatWorker", broken)
    chats = chat_api.Chats(on, db)
    chats._run(threading.Event())
    assert "could not start" in chats.list(1)["message"]


def test_the_app_starts_the_worker_only_when_the_chat_is_on(on, settings, db, monkeypatch):
    started = []
    monkeypatch.setattr("llm.app.Worker.run_forever", lambda self, stop: None)
    monkeypatch.setattr(chat_api.Chats, "_run", lambda self, stop: started.append(self.settings.analysis_url))
    for used in (settings, on):
        with TestClient(create_app(settings=used, conn_factory=db)):
            time.sleep(0.1)
    assert started == ["http://analysis"]
