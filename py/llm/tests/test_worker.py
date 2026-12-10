"""Worker: job dispatch, outcomes and the ai-ready call. The AI functions are replaced by fakes in sys.modules."""

from __future__ import annotations

import sys
import threading
import types

import httpx
import pytest

from llm.budget import DbBudget
from llm.store import DbRepo
from llm.types import BudgetExceeded, LLMError
from llm.worker import Worker


def fake_module(monkeypatch, name: str, function_name: str, function) -> None:
    """Make `llm.<name>` a fake module whose `function_name` is `function`. Works whether or not the real file exists."""
    module = types.ModuleType(f"llm.{name}")
    setattr(module, function_name, function)
    monkeypatch.setitem(sys.modules, f"llm.{name}", module)


def build_worker(settings, db, *, ready_handler=None, client=None):
    transport = httpx.MockTransport(ready_handler or (lambda request: httpx.Response(200)))
    return Worker(settings, DbRepo(db), DbBudget(db, settings), client or object(), ready_transport=transport)


def job_status(db, job_id: int) -> tuple[str, str | None]:
    with db() as conn:
        return conn.execute("SELECT status, error FROM llm.jobs WHERE id = %s", (job_id,)).fetchone()


def test_card_pass_success_runs_the_job_and_posts_ai_ready(monkeypatch, db, settings):
    calls = []
    ready_posts = []

    def run_card_pass(payload, **kwargs):
        calls.append((payload, kwargs))
        return {"checked": 2, "saved": 2, "escalated": 0, "skipped": 0}

    def ready(request):
        ready_posts.append((str(request.url), request.read()))
        return httpx.Response(200)

    fake_module(monkeypatch, "card_pass", "run_card_pass", run_card_pass)
    worker = build_worker(settings, db, ready_handler=ready)
    job_id = DbRepo(db).enqueue("card_pass", 7, {"deck_version_id": 7, "oracle_ids": ["a", "b"]})

    assert worker.process_next() is True

    assert job_status(db, job_id) == ("done", None)
    payload, kwargs = calls[0]
    assert payload == {"deck_version_id": 7, "oracle_ids": ["a", "b"]}
    assert kwargs["job_id"] == job_id
    assert kwargs["settings"] is settings
    assert set(kwargs) == {"settings", "repo", "client", "budget", "job_id"}
    assert ready_posts == [("http://api:8000/api/v1/internal/ai-ready", b'{"deck_version_id":7}')]


def test_ai_ready_failure_is_logged_not_raised(monkeypatch, db, settings):
    fake_module(monkeypatch, "card_pass", "run_card_pass", lambda payload, **kwargs: {})

    def broken(request):
        raise httpx.ConnectError("api is down")

    worker = build_worker(settings, db, ready_handler=broken)
    job_id = DbRepo(db).enqueue("card_pass", 7, {"oracle_ids": []})

    assert worker.process_next() is True
    assert job_status(db, job_id)[0] == "done"


def test_budget_exceeded_marks_the_job_over_budget(monkeypatch, db, settings):
    def run_card_pass(payload, **kwargs):
        raise BudgetExceeded("The monthly AI budget is used up.")

    posts = []
    fake_module(monkeypatch, "card_pass", "run_card_pass", run_card_pass)
    worker = build_worker(settings, db, ready_handler=lambda r: posts.append(r) or httpx.Response(200))
    job_id = DbRepo(db).enqueue("card_pass", 7, {"oracle_ids": []})

    worker.process_next()

    assert job_status(db, job_id) == ("over_budget", "The monthly AI budget is used up.")
    assert posts == []


def test_llm_error_marks_the_job_failed_without_retry(monkeypatch, db, settings):
    attempts = []

    def run_review(payload, **kwargs):
        attempts.append(1)
        raise LLMError("The AI answer was not valid JSON.")

    fake_module(monkeypatch, "review", "run_review", run_review)
    worker = build_worker(settings, db)
    job_id = DbRepo(db).enqueue("review", 3, {"level": "summary", "decklist_hash": "h"})

    worker.process_next()

    assert job_status(db, job_id) == ("failed", "The AI answer was not valid JSON.")
    assert len(attempts) == 1
    assert worker.process_next() is False


def test_unexpected_error_marks_the_job_failed(monkeypatch, db, settings):
    def run_card_pass(payload, **kwargs):
        raise KeyError("oracle_ids")

    fake_module(monkeypatch, "card_pass", "run_card_pass", run_card_pass)
    worker = build_worker(settings, db)
    job_id = DbRepo(db).enqueue("card_pass", 7, {})

    worker.process_next()

    status, error = job_status(db, job_id)
    assert status == "failed"
    assert "KeyError" in error


def test_review_job_runs_run_review(monkeypatch, db, settings):
    seen = []

    def run_review(payload, **kwargs):
        seen.append(payload)
        return {"sections": 4}

    fake_module(monkeypatch, "review", "run_review", run_review)
    worker = build_worker(settings, db)
    job_id = DbRepo(db).enqueue("review", 3, {"level": "summary", "decklist_hash": "h"})

    worker.process_next()

    assert job_status(db, job_id)[0] == "done"
    assert seen == [{"level": "summary", "decklist_hash": "h"}]


def test_empty_queue_returns_false(db, settings):
    assert build_worker(settings, db).process_next() is False


def test_run_forever_returns_once_stopped(db, settings):
    stop = threading.Event()
    stop.set()

    build_worker(settings, db).run_forever(stop)
