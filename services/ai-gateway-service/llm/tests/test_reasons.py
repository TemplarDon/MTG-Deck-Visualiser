"""Suggestion reasons: written once when asked, within the daily limit, naming only cards the user can see."""

from __future__ import annotations

import dataclasses
import json

import pytest

from llm import reasons
from llm.store import DbRepo
from llm.tests.fakes import FakeClient
from llm.types import CardInput, LLMError
from llm.usage import DbUsageLog

HASH = "r" * 64


def _payload(cards, side="add", oracle_id=None, **extra) -> dict:
    return {"deck_version_id": 1, "decklist_hash": HASH, "deck_name": "Deck", "side": side,
            "oracle_id": oracle_id or cards[0][0], "main_themes": ["Artifacts"], "facts": ["Add more untappers."],
            "suggested": [], "analysis": {"cards": [{"oracle_id": cards[1][0], "name": "x", "board": "main"}], "edges": []},
            **extra}


def _run(db, settings, answer):
    repo, client = DbRepo(db), FakeClient(lambda _call: {"reason": answer})
    job = repo.claim_next()
    try:
        reasons.run_reason(job.payload, settings=settings, repo=repo, client=client, usage_log=DbUsageLog(db), job_id=job.id)
    except LLMError:
        repo.finish(job.id, "failed", "bad")
        raise
    repo.finish(job.id, "done")
    return client


def test_nothing_is_written_until_asked_and_then_only_once(db, settings, two_cards):
    repo = DbRepo(db)
    assert reasons.state(HASH, settings=settings, repo=repo) == {
        "status": "on", "daily_limit": settings.reason_daily_limit, "left": settings.reason_daily_limit, "reasons": []}

    asked = reasons.request(_payload(two_cards), settings=settings, repo=repo)
    assert asked["reasons"] == [{"oracle_id": two_cards[0][0], "side": "add", "status": "queued"}]
    assert reasons.request(_payload(two_cards), settings=settings, repo=repo)["left"] == settings.reason_daily_limit - 1

    client = _run(db, settings, "It untaps  your best artifacts.")
    sent = json.loads(client.calls[0].user)
    assert client.calls[0].model == settings.models["summary"]
    assert sent["facts"] == ["Add more untappers."] and sent["card"]["oracle_text"] == two_cards[0][1]
    done = reasons.request(_payload(two_cards), settings=settings, repo=repo)
    assert done["reasons"] == [{"oracle_id": two_cards[0][0], "side": "add", "status": "ready",
                                "text": "It untaps your best artifacts."}]
    assert done["left"] == settings.reason_daily_limit - 1 and repo.claim_next() is None


def test_the_daily_limit_is_shared_and_outlives_a_deleted_deck(db, settings, two_cards):
    repo, one = DbRepo(db), dataclasses.replace(settings, reason_daily_limit=1)
    reasons.request(_payload(two_cards), settings=one, repo=repo)
    _run(db, one, "Fine.")
    other = reasons.request(_payload(two_cards, decklist_hash="s" * 64), settings=one, repo=repo)
    assert other["left"] == 0 and other["reasons"] == [] and "midnight UTC" in other["message"]
    repo.purge_deck_data([1], [HASH])
    assert reasons.state(HASH, settings=one, repo=repo)["left"] == 0
    assert reasons.state(HASH, settings=one, repo=repo)["reasons"] == []
    assert repo.claim_next() is None


def test_a_card_to_add_and_the_same_card_to_cut_are_apart(db, settings, two_cards):
    repo = DbRepo(db)
    for side in ("add", "cut"):
        reasons.request(_payload(two_cards, side=side), settings=settings, repo=repo)
    first, second = _run(db, settings, "One."), _run(db, settings, "Two.")
    assert first.calls[0].system != second.calls[0].system
    assert {(r["side"], r["text"]) for r in reasons.state(HASH, settings=settings, repo=repo)["reasons"]} == {
        ("add", "One."), ("cut", "Two.")}


@pytest.mark.parametrize("answer", ["", "word " * 200, None])
def test_a_useless_answer_is_refused_and_can_be_asked_again(db, settings, two_cards, answer):
    repo = DbRepo(db)
    reasons.request(_payload(two_cards), settings=settings, repo=repo)
    with pytest.raises(LLMError):
        _run(db, settings, answer)
    assert reasons.state(HASH, settings=settings, repo=repo)["reasons"][0]["status"] == "failed"
    assert reasons.request(_payload(two_cards), settings=settings, repo=repo)["reasons"][0]["status"] == "queued"


def test_only_cards_the_user_can_see_may_be_named(db, settings, conn_factory):
    with conn_factory() as conn:
        rows = conn.execute("SELECT oracle_id, name FROM card.cards WHERE name LIKE '% %' AND name NOT LIKE '%//%' "
                            "ORDER BY length(name) DESC, name LIMIT 4").fetchall()
    card, in_deck, suggested, stranger = rows
    repo = DbRepo(db)
    payload = _payload([card, in_deck], suggested=[suggested[1]])
    reasons.request(payload, settings=settings, repo=repo)
    with pytest.raises(LLMError, match="outside the deck"):
        _run(db, settings, f"Better than {stranger[1]}.")
    reasons.request(payload, settings=settings, repo=repo)
    _run(db, settings, f"{card[1]} helps {in_deck[1]} and {suggested[1]}.")
    assert reasons.state(HASH, settings=settings, repo=repo)["reasons"][0]["status"] == "ready"


def test_with_the_ai_off_nothing_is_queued(db, settings, two_cards):
    off = dataclasses.replace(settings, missing=["LLM_API_KEY"])
    out = reasons.request(_payload(two_cards), settings=off, repo=DbRepo(db))
    assert (out["status"], out["left"], out["reasons"]) == ("off", 0, []) and "LLM_API_KEY" in out["message"]
    assert DbRepo(db).claim_next() is None


def test_related_cards_do_the_same_things_first_then_come_the_partners():
    def card(i, *roles, type_line="Artifact"):
        return CardInput(i, i.title(), type_line, "", "", [{"keyword": k, "role": "enabler", "source": s} for k, s in roles])

    me = card("me", ("ramp", "regex"), ("draw", "regex"), ("artifacts", "type"))
    deck = [me, card("one", ("ramp", "regex")), card("both", ("ramp", "regex"), ("draw", "regex")),
            card("type", ("artifacts", "type")), card("friend"), card("land", ("ramp", "regex"), type_line="Land")]
    edges = [{"a": "friend", "b": "me", "strength": 50}, {"a": "me", "b": "both", "strength": 90}]
    assert [c.oracle_id for c in reasons.related(me, deck, {"edges": edges})] == ["both", "one", "friend"]


def test_the_endpoints(db, settings):
    from fastapi.testclient import TestClient

    from llm.app import create_app

    with TestClient(create_app(dataclasses.replace(settings, missing=["LLM_API_KEY"]), db)) as client:
        body = client.get(f"/suggestion-reasons/{HASH}").json()
        assert body["status"] == "off" and body["reasons"] == []
        assert client.post("/jobs/suggestion-reason", json={"side": "swap"}).status_code == 422
