"""Background worker: takes queued jobs from llm.jobs one at a time and runs them.

The AI logic lives in card_pass.run_card_pass and review.run_review; they are imported when a job runs, so this
module loads even before they exist.
"""

from __future__ import annotations

import importlib
import logging
import threading
from typing import Any

import httpx

from llm.config import Settings
from llm.store import Job
from llm.types import BudgetExceeded, LLMError

log = logging.getLogger("llm.worker")

IDLE_SECONDS = 2
READY_TIMEOUT_SECONDS = 30


class Worker:
    """Runs jobs. `ready_transport` exists so tests can stub the ai-ready call."""

    def __init__(self, settings: Settings, repo: Any, budget: Any, client: Any, *,
                 ready_transport: httpx.BaseTransport | None = None):
        self.settings = settings
        self.repo = repo
        self.budget = budget
        self.client = client
        self._ready_transport = ready_transport

    def run_forever(self, stop_event: threading.Event) -> None:
        """Process jobs until stop_event is set; sleep IDLE_SECONDS when the queue is empty."""
        while not stop_event.is_set():
            try:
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
        except BudgetExceeded as e:
            self.repo.finish(job.id, "over_budget", str(e))
            return
        except LLMError as e:
            log.warning("job %s failed: %s", job.id, e)
            self.repo.finish(job.id, "failed", str(e))
            return
        except Exception as e:
            log.exception("job %s failed", job.id)
            self.repo.finish(job.id, "failed", f"{type(e).__name__}: {e}")
            return
        self.repo.finish(job.id, "done")
        if job.kind == "card_pass":
            self._notify_ai_ready(job.deck_version_id)

    def _dispatch(self, job: Job) -> None:
        if job.kind == "card_pass":
            module = importlib.import_module("llm.card_pass")
            module.run_card_pass(job.payload, **self._kwargs(job))
        elif job.kind == "review":
            module = importlib.import_module("llm.review")
            module.run_review(job.payload, **self._kwargs(job))
        else:
            raise LLMError(f"unknown job kind: {job.kind}")

    def _kwargs(self, job: Job) -> dict[str, Any]:
        return {"settings": self.settings, "repo": self.repo, "client": self.client,
                "budget": self.budget, "job_id": job.id}

    def _notify_ai_ready(self, deck_version_id: int) -> None:
        """Tell the api the card pass finished. Failures are logged, never raised, never retried."""
        url = f"{self.settings.api_url}/api/v1/internal/ai-ready"
        try:
            with httpx.Client(timeout=READY_TIMEOUT_SECONDS, transport=self._ready_transport) as http:
                response = http.post(url, json={"deck_version_id": deck_version_id})
            if response.status_code >= 300:
                log.warning("ai-ready for deck version %s answered %s", deck_version_id, response.status_code)
        except Exception as e:
            log.warning("ai-ready for deck version %s failed: %s", deck_version_id, type(e).__name__)
