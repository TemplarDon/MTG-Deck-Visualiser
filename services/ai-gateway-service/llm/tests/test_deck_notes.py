"""Deck notes: queued once, written in batches, rewritten only when what they were written from changes."""

from __future__ import annotations

import copy
import dataclasses

from llm import deck_notes
from llm.store import DbRepo
from llm.types import ChatResult, Usage
from llm.usage import DbUsageLog

HASH = "n" * 64


class Client:
    def __init__(self, skip: set[str] = frozenset()):
        self.calls: list[str] = []
        self.skip = skip

    def chat_json(self, *, model, system, user, schema_name, schema):
        import json
        cards = json.loads(user)["cards"]
        self.calls.append(model)
        return ChatResult({"notes": [{"oracle_id": c["oracle_id"], "note": f"Does work: {c['name']}."}
                                     for c in cards if c["oracle_id"] not in self.skip]}, Usage(1, 0, 1), model)


def _analysis() -> dict:
    cards = [{"oracle_id": i, "name": n, "board": "main", "type_line": t, "tags": []}
             for i, n, t in (("a", "Altar", "Artifact"), ("b", "Bloodghast", "Creature"), ("m", "Forest", "Basic Land"))]
    cards.append({"oracle_id": "x", "name": "Maybe", "board": "maybe", "type_line": "Creature", "tags": []})
    return {"cards": cards, "edges": [{"a": "a", "b": "b", "strength": 60}]}


def _payload() -> dict:
    return {"deck_version_id": 1, "decklist_hash": HASH, "deck_name": "Deck", "analysis": _analysis()}


def _run(db, repo, settings, client):
    job = repo.claim_next()
    deck_notes.run_deck_notes(job.payload, settings=settings, repo=repo, client=client, usage_log=DbUsageLog(db), job_id=job.id)
    repo.finish(job.id, "done")


def test_basic_lands_and_maybeboard_get_no_note_and_partners_are_named():
    items = deck_notes.card_items(_analysis(), {"a": "Sacrifices things."})
    assert [i["name"] for i in items] == ["Altar", "Bloodghast"]
    assert items[0]["partners"] == ["Bloodghast"] and items[0]["general_note"] == "Sacrifices things."


def test_notes_are_queued_once_then_stored(db, settings):
    with db() as conn:
        conn.execute("TRUNCATE llm.deck_notes")
    repo, client = DbRepo(db), Client()

    assert deck_notes.request(_payload(), settings=settings, repo=repo) == ("queued", [])
    assert deck_notes.request(_payload(), settings=settings, repo=repo)[0] == "queued"
    _run(db, repo, settings, client)

    state, notes = deck_notes.request(_payload(), settings=settings, repo=repo)
    assert state == "ready" and sorted(n["oracle_id"] for n in notes) == ["a", "b"]
    assert client.calls == [settings.models["card"]] and repo.claim_next() is None


def test_a_changed_partner_list_rewrites_the_note_and_keeps_the_old_one_meanwhile(db, settings):
    with db() as conn:
        conn.execute("TRUNCATE llm.deck_notes")
    repo = DbRepo(db)
    deck_notes.request(_payload(), settings=settings, repo=repo)
    _run(db, repo, settings, Client())

    changed = copy.deepcopy(_payload())
    changed["analysis"]["edges"] = []
    state, notes = deck_notes.request(changed, settings=settings, repo=repo)
    assert state == "queued" and len(notes) == 2


def test_a_card_the_model_leaves_out_is_not_asked_again(db, settings):
    with db() as conn:
        conn.execute("TRUNCATE llm.deck_notes")
    repo, one_at_a_time = DbRepo(db), dataclasses.replace(settings, batch_size=25)
    deck_notes.request(_payload(), settings=one_at_a_time, repo=repo)
    _run(db, repo, one_at_a_time, Client(skip={"b"}))

    state, notes = deck_notes.request(_payload(), settings=one_at_a_time, repo=repo)
    assert state == "ready" and [n["oracle_id"] for n in notes] == ["a"]
    assert repo.claim_next() is None


def test_purge_removes_the_notes(db, settings):
    repo = DbRepo(db)
    repo.save_deck_note(HASH, "a", settings.note_prompt_version, "basis", "m", "note")
    repo.purge_deck_data([], [HASH])
    assert repo.deck_notes(HASH, settings.note_prompt_version) == {}
