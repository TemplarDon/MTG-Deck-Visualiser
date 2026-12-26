"""Background worker: takes queued jobs from llm.jobs one at a time and runs them.

The AI logic lives in card_pass.run_card_pass and review.run_review; they are imported when a job runs, so this
module loads even before they exist.
"""

from __future__ import annotations

import importlib
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx

from llm.config import Settings
from llm.store import MAX_ATTEMPTS, Job
from llm.types import LLMError

log = logging.getLogger("llm.worker")

IDLE_SECONDS = 2
READY_TIMEOUT_SECONDS = 30
JOB_RETRY_WAITS = (30, 300)    # seconds before the second and third try of a failed job
READY_RETRY_WAITS = (2, 10)    # seconds before the second and third ai-ready call
STUCK_CHECK_SECONDS = 60


class Worker:
    """Runs jobs. `ready_transport` exists so tests can stub the ai-ready call."""

    def __init__(self, settings: Settings, repo: Any, usage_log: Any, client: Any, *,
                 ready_transport: httpx.BaseTransport | None = None,
                 sleep: Callable[[float], None] = time.sleep):
        self.settings = settings
        self.repo = repo
        self.usage_log = usage_log
        self.client = client
        self._ready_transport = ready_transport
        self._sleep = sleep

    def run_forever(self, stop_event: threading.Event) -> None:
        """Process jobs until stop_event is set; sleep IDLE_SECONDS when the queue is empty."""
        next_check = 0.0
        while not stop_event.is_set():
            try:
                if time.monotonic() >= next_check:
                    next_check = time.monotonic() + STUCK_CHECK_SECONDS
                    self.repo.reset_stuck()
                worked = self.process_next()
            except Exception:  # the database may be down for a moment; keep the thread alive
                log.exception("worker loop failed; retrying")
                worked = False
            if not worked:
                stop_event.wait(IDLE_SECONDS)

    def process_next(self) -> bool:
        """Claim and run one job. Returns False when there was no job."""
        job = self.repo.claim_next()
        if job is None:
            return False
        self._run(job)
        return True

    def _run(self, job: Job) -> None:
        try:
            self._dispatch(job)
        except LLMError as e:
            log.warning("job %s failed: %s", job.id, e)
            self._failed(job, str(e))
            return
        except Exception as e:
            log.exception("job %s failed", job.id)
            self._failed(job, f"{type(e).__name__}: {e}")
            return
        self.repo.finish(job.id, "done")
        if job.kind == "card_pass":
            self._notify_ai_ready(job.deck_version_id)
        elif job.kind == "review" and job.payload.get("level") == "summary":
            self._queue_deck_notes(job)
            self._queue_keyword_proposals(job)

    def _queue_deck_notes(self, job: Job) -> None:
        """The deck notes are built on the summary, so they follow it. A failure here only delays them: reading
        the deck asks for them again."""
        try:
            module = importlib.import_module("llm.deck_notes")
            module.request(job.payload, settings=self.settings, repo=self.repo)
        except Exception:
            log.exception("could not queue deck notes after job %s", job.id)

    def _queue_keyword_proposals(self, job: Job) -> None:
        """Keyword proposals also follow the summary. A failure here never affects the review or the notes."""
        try:
            module = importlib.import_module("llm.keyword_proposals")
            module.request(job.payload, settings=self.settings, repo=self.repo)
        except Exception:
            log.exception("could not queue keyword proposals after job %s", job.id)

    def _failed(self, job: Job, error: str) -> None:
        """Try the job again later, or leave it failed after MAX_ATTEMPTS tries."""
        if job.attempts < MAX_ATTEMPTS:
            self.repo.retry(job.id, JOB_RETRY_WAITS[job.attempts - 1], error)
        else:
            self.repo.finish(job.id, "failed", error)

    def _dispatch(self, job: Job) -> None:
        if job.kind == "card_pass":
            module = importlib.import_module("llm.card_pass")
            module.run_card_pass(job.payload, **self._kwargs(job))
        elif job.kind == "review":
            module = importlib.import_module("llm.review")
            module.run_review(job.payload, **self._kwargs(job))
        elif job.kind == "deck_notes":
            module = importlib.import_module("llm.deck_notes")
            module.run_deck_notes(job.payload, **self._kwargs(job))
        elif job.kind == "keywords":
            module = importlib.import_module("llm.keyword_proposals")
            module.run_keyword_proposals(job.payload, **self._kwargs(job))
        elif job.kind == "suggestion_reason":
            module = importlib.import_module("llm.reasons")
            module.run_reason(job.payload, **self._kwargs(job))
        else:
            raise LLMError(f"unknown job kind: {job.kind}")

    def _kwargs(self, job: Job) -> dict[str, Any]:
        return {"settings": self.settings, "repo": self.repo, "client": self.client,
                "usage_log": self.usage_log, "job_id": job.id}

    def _notify_ai_ready(self, deck_version_id: int) -> None:
        """Tell the api the card pass finished, trying up to three times. Failures are logged, never raised.

        A lost call only delays things: the next read of the deck sees the new AI answers.
        """
        url = f"{self.settings.api_url}/api/v1/internal/ai-ready"
        for wait in (*READY_RETRY_WAITS, None):
            try:
                with httpx.Client(timeout=READY_TIMEOUT_SECONDS, transport=self._ready_transport) as http:
                    response = http.post(url, json={"deck_version_id": deck_version_id})
                if response.status_code < 300:
                    return
                log.warning("ai-ready for deck version %s answered %s", deck_version_id, response.status_code)
                if response.status_code < 500:   # asking again won't change a refusal
                    return
            except Exception as e:
                log.warning("ai-ready for deck version %s failed: %s", deck_version_id, type(e).__name__)
            if wait is not None:
                self._sleep(wait)
