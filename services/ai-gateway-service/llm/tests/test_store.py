"""DbRepo: card inputs, card results, reviews and the job queue, against the mtg_test_llm database."""

from __future__ import annotations

import hashlib

import psycopg

from llm.store import DbRepo
from mtg_common import db as mtg_db

TEST_URL = mtg_db.test_database_url()


def card_result(oracle_id: str, text_hash: str, confidence: str = "high", note: str = "first") -> dict:
    return {
        "oracle_id": oracle_id, "model": "gpt-6-luna", "prompt_version": "card-v1",
        "confirm": ["landfall"], "remove": [], "add": [], "note": note, "confidence": confidence,
        "created_at": "2026-12-10T10:00:00Z",
    }


def test_load_cards_keeps_input_order_and_hashes_the_text(db, two_cards):
    repo = DbRepo(db)
    (first_id, first_text), (second_id, second_text) = two_cards

    cards = repo.load_cards([second_id, "00000000-0000-0000-0000-000000000000", first_id])

    assert [c.oracle_id for c in cards] == [second_id, first_id]
    assert cards[1].oracle_text_hash == hashlib.sha256(first_text.encode()).hexdigest()
    assert cards[0].oracle_text == second_text
    assert cards[0].name and isinstance(cards[0].type_line, str)


def test_load_cards_includes_baseline_tags(db, two_cards):
    oracle_id = two_cards[0][0]
    with db() as conn:
        # Other suites leave real tags behind in a shared test database.
        conn.execute("DELETE FROM analysis.card_mechanics WHERE oracle_id = %s", (oracle_id,))
        conn.execute("INSERT INTO analysis.card_mechanics (oracle_id, keyword, role, source, rules_version) "
                     "VALUES (%s, 'landfall', 'enabler', 'regex', 'test-rules')", (oracle_id,))

    card = DbRepo(db).load_cards([oracle_id])[0]

    assert card.baseline == [{"keyword": "landfall", "role": "enabler", "source": "regex"}]
    with db() as conn:
        conn.execute("DELETE FROM analysis.card_mechanics WHERE rules_version = 'test-rules'")


def test_card_result_upsert_and_current_results(db, two_cards):
    repo = DbRepo(db)
    oracle_id = two_cards[0][0]

    repo.save_card_result(card_result(oracle_id, "hash-a"), "hash-a", "gpt-6-luna")
    assert repo.current_card_results([oracle_id], "card-v1") == {oracle_id: "hash-a"}

    repo.save_card_result(card_result(oracle_id, "hash-b", confidence="low", note="second"), "hash-b", "gpt-6.1-terra")
    assert repo.current_card_results([oracle_id], "card-v1") == {oracle_id: "hash-b"}

    with db() as conn:
        row = conn.execute("SELECT model, confidence, result->>'note' FROM llm.card_llm_tags "
                           "WHERE oracle_id = %s", (oracle_id,)).fetchone()
    assert row == ("gpt-6.1-terra", "low", "second")


def test_results_for_another_prompt_version_are_not_current(db, two_cards):
    repo = DbRepo(db)
    oracle_id = two_cards[0][0]
    repo.save_card_result(card_result(oracle_id, "hash-a"), "hash-a", "gpt-6-luna")

    assert repo.current_card_results([oracle_id], "card-v2") == {}
    assert repo.stored_card_tags([oracle_id], "card-v1")[oracle_id][0] == "hash-a"


def test_review_upsert(db):
    repo = DbRepo(db)
    sections = [{"heading": "Game plan", "body": "Ramp into big threats."}]

    assert repo.get_review("abc", "summary", "review-v1") is None
    repo.save_review("abc", "summary", "review-v1", "gpt-6-luna", sections)
    stored = repo.get_review("abc", "summary", "review-v1")
    assert stored["sections"] == sections
    assert stored["model"] == "gpt-6-luna"
    assert stored["created_at"].tzinfo is not None

    repo.save_review("abc", "summary", "review-v1", "gpt-6.1-terra", [{"heading": "x", "body": "y"}])
    assert repo.get_review("abc", "summary", "review-v1")["model"] == "gpt-6.1-terra"
    assert repo.get_review("abc", "deep", "review-v1") is None


def test_enqueue_claim_and_finish(db):
    repo = DbRepo(db)
    job_id = repo.enqueue("card_pass", 42, {"deck_version_id": 42, "oracle_ids": ["a"]})

    job = repo.claim_next()

    assert job.id == job_id
    assert (job.kind, job.deck_version_id, job.status, job.attempts) == ("card_pass", 42, "running", 1)
    assert job.payload == {"deck_version_id": 42, "oracle_ids": ["a"]}
    assert repo.claim_next() is None

    repo.finish(job_id, "done")
    assert repo.latest_job(42, "card_pass").status == "done"


def test_finish_rejects_a_non_final_state(db):
    repo = DbRepo(db)
    job_id = repo.enqueue("card_pass", 1, {})

    try:
        repo.finish(job_id, "running")
    except ValueError:
        pass
    else:
        raise AssertionError("finish accepted 'running'")


def test_two_claims_never_return_the_same_job(db):
    repo = DbRepo(db)
    first = repo.enqueue("card_pass", 1, {})
    second = repo.enqueue("card_pass", 2, {})

    claimed = [repo.claim_next().id, repo.claim_next().id]

    assert sorted(claimed) == sorted([first, second])
    assert repo.claim_next() is None


def test_claim_skips_a_job_another_session_has_locked(db):
    repo = DbRepo(db)
    locked_id = repo.enqueue("card_pass", 1, {})
    free_id = repo.enqueue("card_pass", 2, {})
    holder = psycopg.connect(TEST_URL)
    try:
        holder.execute("SELECT id FROM llm.jobs WHERE id = %s FOR UPDATE", (locked_id,)).fetchone()
        job = repo.claim_next()
    finally:
        holder.rollback()
        holder.close()

    assert job.id == free_id


def test_reset_stuck_requeues_only_old_running_jobs(db):
    repo = DbRepo(db)
    old_id = repo.enqueue("card_pass", 1, {})
    fresh_id = repo.enqueue("card_pass", 2, {})
    repo.claim_next()
    repo.claim_next()
    with db() as conn:
        conn.execute("UPDATE llm.jobs SET started_at = now() - interval '20 minutes' WHERE id = %s", (old_id,))

    assert repo.reset_stuck() == 1

    with db() as conn:
        statuses = dict(conn.execute("SELECT id, status FROM llm.jobs").fetchall())
    assert statuses == {old_id: "queued", fresh_id: "running"}


def test_latest_job_filters_by_level_and_review_hash(db):
    repo = DbRepo(db)
    repo.enqueue("review", 5, {"decklist_hash": "h1", "level": "summary"})
    deep_id = repo.enqueue("review", 5, {"decklist_hash": "h1", "level": "deep"})
    repo.enqueue("card_pass", 5, {"oracle_ids": []})

    assert repo.latest_job(5, "review").id == deep_id
    assert repo.latest_job(5, "review", level="summary").payload["level"] == "summary"
    assert repo.latest_job(5, "card_pass").kind == "card_pass"
    assert repo.latest_review_job("h1", "deep").id == deep_id
    assert repo.latest_review_job("nope", "deep") is None
    assert repo.latest_job(99, "card_pass") is None
