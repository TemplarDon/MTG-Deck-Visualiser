"""HTTP routes through FastAPI's TestClient, against the mtg_test_llm database.

Responses are checked against the generated models in mtg_common.analysis_models (AIStatus, DeckReview, CardAITags)
and mtg_common.llm_models (Usage). TestClient is used without a context manager, so the lifespan (and the worker
thread) never starts and queued jobs stay queued."""

from __future__ import annotations

import dataclasses
import hashlib
from typing import Any

import pytest
from fastapi.testclient import TestClient

from llm.app import create_app
from llm.store import DbRepo
from mtg_common.analysis_models import AIStatus, CardAITags, DeckAnalysis, DeckReview
from mtg_common.llm_models import Usage as UsageModel

HASH = "f" * 64
SECTIONS = [{"heading": "Game plan", "body": "Ramp into threats."}]


def minimal(schema: dict[str, Any], root: dict[str, Any]) -> Any:
    """A smallest value that validates against a JSON schema (required fields only)."""
    if "$ref" in schema:
        return minimal(root["$defs"][schema["$ref"].split("/")[-1]], root)
    if "anyOf" in schema:
        options = [s for s in schema["anyOf"] if s.get("type") != "null"]
        return minimal(options[0], root) if options else None
    if "enum" in schema:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object":
        props = schema.get("properties", {})
        return {k: minimal(props[k], root) for k in schema.get("required", [])}
    if kind == "array":
        return []
    if kind == "string":
        return "2026-12-10T10:00:00Z" if schema.get("format") == "date-time" else "x"
    if kind in ("integer", "number"):
        return schema.get("minimum", 0)
    if kind == "boolean":
        return False
    return None


@pytest.fixture
def analysis_body() -> dict[str, Any]:
    """A DeckAnalysis that validates against the generated model."""
    schema = DeckAnalysis.model_json_schema()
    body = minimal(schema, schema)
    body["deck_version_id"] = 1
    DeckAnalysis.model_validate(body)
    return body


def review_body(analysis: dict[str, Any], level: str = "summary", decklist_hash: str = HASH) -> dict[str, Any]:
    return {"deck_version_id": 9, "decklist_hash": decklist_hash, "level": level,
            "deck_name": "Test deck", "analysis": analysis}


@pytest.fixture
def enabled(settings, db):
    return TestClient(create_app(settings=settings, conn_factory=db))


@pytest.fixture
def disabled(settings, db):
    return TestClient(create_app(settings=dataclasses.replace(settings, api_key="", missing=["LLM_API_KEY"]), conn_factory=db))


def jobs(db) -> list[tuple]:
    with db() as conn:
        return conn.execute("SELECT kind, deck_version_id, status FROM llm.jobs ORDER BY id").fetchall()


def card_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


# Disabled: no key set

def test_disabled_card_pass_is_off(disabled, db, two_cards):
    response = disabled.post("/jobs/card-pass", json={"deck_version_id": 4, "oracle_ids": [two_cards[0][0]]})

    assert response.status_code == 202
    status = AIStatus.model_validate(response.json())
    assert status.state == "off"
    assert "LLM_API_KEY" in status.message
    assert jobs(db) == []


def test_disabled_status_and_review_are_off(disabled, db, analysis_body):
    assert AIStatus.model_validate(disabled.get("/status/4").json()).state == "off"

    response = disabled.post("/jobs/review", json=review_body(analysis_body))

    assert response.status_code == 202
    assert DeckReview.model_validate(response.json()).status == "off"
    assert jobs(db) == []


def test_disabled_review_get_without_a_request_is_404(disabled):
    response = disabled.get("/reviews/abc", params={"level": "summary"})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "not_found"


# Card pass

def test_enabled_card_pass_queues_then_reports_queued(enabled, db, two_cards):
    ids = [two_cards[0][0], two_cards[1][0]]

    response = enabled.post("/jobs/card-pass", json={"deck_version_id": 4, "oracle_ids": ids})

    assert response.status_code == 202
    status = AIStatus.model_validate(response.json())
    assert (status.state, status.cards_total, status.cards_done) == ("queued", 2, 0)
    assert jobs(db) == [("card_pass", 4, "queued")]
    with db() as conn:
        payload = conn.execute("SELECT payload FROM llm.jobs").fetchone()[0]
    assert payload == {"deck_version_id": 4, "oracle_ids": ids}

    status = AIStatus.model_validate(enabled.get("/status/4").json())
    assert status.state == "queued"


def test_forced_card_pass_queues_even_when_every_card_is_current(enabled, db, settings, two_cards):
    repo = DbRepo(db)
    ids = [c[0] for c in two_cards]
    for oracle_id, text in two_cards:
        repo.save_card_result(
            {"oracle_id": oracle_id, "model": "m", "prompt_version": settings.card_prompt_version,
             "confirm": [], "remove": [], "add": [], "note": None, "confidence": "high"},
            card_hash(text), "m")

    response = enabled.post("/jobs/card-pass", json={"deck_version_id": 5, "oracle_ids": ids, "force": True})

    status = AIStatus.model_validate(response.json())
    assert (status.state, status.cards_total) == ("queued", 2)
    assert jobs(db) == [("card_pass", 5, "queued")]
    with db() as conn:
        payload = conn.execute("SELECT payload FROM llm.jobs").fetchone()[0]
    assert payload == {"deck_version_id": 5, "oracle_ids": ids, "force": True}


def test_a_forced_card_pass_is_not_merged_with_a_queued_normal_one(enabled, db, two_cards):
    ids = [two_cards[0][0]]
    enabled.post("/jobs/card-pass", json={"deck_version_id": 6, "oracle_ids": ids})

    enabled.post("/jobs/card-pass", json={"deck_version_id": 6, "oracle_ids": ids, "force": True})

    assert jobs(db) == [("card_pass", 6, "queued"), ("card_pass", 6, "queued")]


def test_card_pass_is_ready_without_queuing_when_every_card_is_current(enabled, db, settings, two_cards):
    repo = DbRepo(db)
    for oracle_id, text in two_cards:
        repo.save_card_result(
            {"oracle_id": oracle_id, "model": "m", "prompt_version": settings.card_prompt_version,
             "confirm": [], "remove": [], "add": [], "note": None, "confidence": "high"},
            card_hash(text), "m")

    response = enabled.post("/jobs/card-pass", json={"deck_version_id": 5, "oracle_ids": [c[0] for c in two_cards]})

    status = AIStatus.model_validate(response.json())
    assert (status.state, status.cards_total, status.cards_done) == ("ready", 2, 2)
    assert jobs(db) == []


def test_status_follows_the_latest_job(enabled, db, two_cards):
    repo = DbRepo(db)
    job_id = repo.enqueue("card_pass", 8, {"deck_version_id": 8, "oracle_ids": [two_cards[0][0]]})
    assert AIStatus.model_validate(enabled.get("/status/8").json()).state == "queued"

    repo.claim_next()
    assert AIStatus.model_validate(enabled.get("/status/8").json()).state == "running"

    repo.finish(job_id, "done")
    status = AIStatus.model_validate(enabled.get("/status/8").json())
    assert (status.state, status.cards_total, status.cards_done) == ("ready", 1, 0)

    repo.finish(job_id, "failed", "boom")
    status = AIStatus.model_validate(enabled.get("/status/8").json())
    assert status.state == "failed"
    assert status.message


def test_status_without_a_job_is_ready_with_zero_counts(enabled):
    status = AIStatus.model_validate(enabled.get("/status/404").json())

    assert (status.state, status.cards_total, status.cards_done) == ("ready", 0, 0)


def test_status_counts_only_current_results(enabled, db, settings, two_cards):
    repo = DbRepo(db)
    (first_id, first_text), (second_id, _) = two_cards
    repo.enqueue("card_pass", 6, {"deck_version_id": 6, "oracle_ids": [first_id, second_id]})
    repo.save_card_result(
        {"oracle_id": first_id, "model": "m", "prompt_version": settings.card_prompt_version,
         "confirm": [], "remove": [], "add": [], "note": None, "confidence": "high"},
        card_hash(first_text), "m")

    status = AIStatus.model_validate(enabled.get("/status/6").json())

    assert (status.cards_total, status.cards_done) == (2, 1)


# Review

def test_review_cache_hit_returns_ready_without_a_job(enabled, db, settings, analysis_body):
    DbRepo(db).save_review(HASH, "summary", settings.review_prompt_version, "gpt-6-luna", SECTIONS)

    response = enabled.post("/jobs/review", json=review_body(analysis_body))

    assert response.status_code == 202
    review = DeckReview.model_validate(response.json())
    assert review.status == "ready"
    assert [s.heading for s in review.sections] == ["Game plan"]
    assert jobs(db) == []


def test_review_is_queued_then_visible_on_get(enabled, db, analysis_body):
    response = enabled.post("/jobs/review", json=review_body(analysis_body, level="deep"))

    assert DeckReview.model_validate(response.json()).status == "queued"
    assert jobs(db) == [("review", 9, "queued")]
    review = DeckReview.model_validate(enabled.get("/reviews/" + HASH, params={"level": "deep"}).json())
    assert review.status == "queued"
    assert review.level == "deep"


def test_get_review_reports_a_failed_job_and_404s_when_never_requested(enabled, db, analysis_body):
    assert enabled.get("/reviews/" + HASH, params={"level": "summary"}).status_code == 404
    enabled.post("/jobs/review", json=review_body(analysis_body))
    job_id = DbRepo(db).claim_next().id
    DbRepo(db).finish(job_id, "failed", "boom")

    review = DeckReview.model_validate(enabled.get("/reviews/" + HASH, params={"level": "summary"}).json())

    assert review.status == "failed"


def test_get_review_needs_a_valid_level(enabled):
    response = enabled.get("/reviews/" + HASH, params={"level": "medium"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


def test_review_body_is_validated(enabled):
    response = enabled.post("/jobs/review", json={"deck_version_id": 1})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


# Cards and usage

def test_cards_ai_returns_only_current_results(enabled, db, settings, two_cards):
    repo = DbRepo(db)
    (first_id, first_text), (second_id, second_text) = two_cards
    for oracle_id, text in ((first_id, first_text), (second_id, "an older text")):
        repo.save_card_result(
            {"oracle_id": oracle_id, "model": "gpt-6-luna", "prompt_version": settings.card_prompt_version,
             "confirm": ["landfall"], "remove": [], "add": [], "note": "A note.", "confidence": "high",
             "created_at": "2026-12-10T10:00:00Z"},
            card_hash(text), "gpt-6-luna")

    response = enabled.post("/cards/ai", json={"oracle_ids": [second_id, first_id, "missing"]})

    assert response.status_code == 200
    cards = response.json()["cards"]
    assert [c["oracle_id"] for c in cards] == [first_id]
    CardAITags.model_validate(cards[0])


def test_usage_shape(enabled, db, settings):
    with db() as conn:
        conn.execute("INSERT INTO llm.usage (purpose, model, input_tokens, output_tokens) VALUES ('card', 'm', 1000, 200)")

    response = enabled.get("/usage")

    assert response.status_code == 200
    usage = UsageModel.model_validate(response.json())
    assert usage.enabled is True
    assert usage.calls == 1
    assert (usage.input_tokens, usage.output_tokens) == (1000, 200)
    assert usage.models == settings.models
    assert len(usage.month) == 7


def test_usage_reports_disabled(disabled):
    assert UsageModel.model_validate(disabled.get("/usage").json()).enabled is False


def test_health(enabled):
    assert enabled.get("/health").json() == {"status": "ok"}


def test_card_pass_body_is_validated(enabled):
    response = enabled.post("/jobs/card-pass", json={"deck_version_id": "x"})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_failed"


# Purge: deleting a deck clears its own data, never the shared per-card results

def test_purge_removes_deck_jobs_and_reviews_but_keeps_card_results(enabled, db, two_cards):
    oracle_id, text = two_cards[0]
    repo = DbRepo(db)
    repo.enqueue("card_pass", 7, {"deck_version_id": 7, "oracle_ids": [oracle_id]})
    repo.enqueue("card_pass", 8, {"deck_version_id": 8, "oracle_ids": [oracle_id]})
    repo.save_review(HASH, "summary", "v1", "m", SECTIONS)
    repo.save_review("e" * 64, "summary", "v1", "m", SECTIONS)
    repo.save_card_result({"oracle_id": oracle_id, "prompt_version": "v1", "confidence": "high"},
                          card_hash(text), "m")

    response = enabled.post("/purge", json={"deck_version_ids": [7], "decklist_hashes": [HASH]})

    assert response.status_code == 200
    assert response.json() == {"jobs_deleted": 1, "reviews_deleted": 1, "chats_deleted": 0}
    assert [row[1] for row in jobs(db)] == [8]
    assert repo.get_review(HASH, "summary", "v1") is None
    assert repo.get_review("e" * 64, "summary", "v1") is not None
    with db() as conn:
        assert conn.execute("SELECT count(*) FROM llm.card_llm_tags").fetchone()[0] == 1
