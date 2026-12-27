"""llm HTTP app: queues AI card checks and deck reviews, and returns their stored results.

Contract: contracts/ai-gateway-service.yaml. Errors always use the shape {"error": {"code", "message"}}.
With no LLM_API_KEY every AI status is "off" and nothing is sent to a provider.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Iterator
from contextlib import asynccontextmanager
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from mtg_common import db as mtg_db
from mtg_common.analysis_models import AIStatus, CardAITags, DeckAnalysis, DeckReview
from mtg_common.llm_models import Usage as UsageModel

from llm.agent import api as chat_api
from llm import config, deck_notes, keyword_proposals, reasons
from llm.usage import DbUsageLog, month_start
from llm.client import OpenAICompatClient
from llm.config import Settings
from llm.store import DbRepo, Job
from llm.worker import Worker

log = logging.getLogger("llm.app")

FAILED_MESSAGE = "The AI check failed. The rest of the deck works as usual."

NOTES_FAILED_MESSAGE = "The card notes couldn't be written. They are tried again in ten minutes."

# Job state -> AIStatus / DeckReview state. A finished card pass is "ready".
JOB_STATE = {"queued": "queued", "running": "running", "done": "ready", "failed": "failed"}
STATUS_CODES = {404: "not_found", 422: "validation_failed", 503: "service_unavailable"}


class CardPassRequest(BaseModel):
    deck_version_id: int
    oracle_ids: list[str]
    force: bool = False   # re-ask these cards even when a current answer is stored; the new answer replaces it


class ReviewRequest(BaseModel):
    deck_version_id: int
    decklist_hash: str
    level: Literal["summary", "deep"]
    deck_name: str
    analysis: DeckAnalysis


class NotesRequest(BaseModel):
    deck_version_id: int
    decklist_hash: str
    deck_name: str
    analysis: DeckAnalysis


class ReasonRequest(BaseModel):
    deck_version_id: int
    decklist_hash: str
    deck_name: str
    side: Literal["add", "cut"]
    oracle_id: str
    main_themes: list[str]
    facts: list[str]
    suggested: list[str]
    analysis: DeckAnalysis


class CardsRequest(BaseModel):
    oracle_ids: list[str]


class PurgeRequest(BaseModel):
    deck_version_ids: list[int]
    decklist_hashes: list[str]
    deck_ids: list[int] = []      # decks that are gone: their conversations go too


def error_response(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def create_app(settings: Settings | None = None,
               conn_factory: Callable[[], Any] | None = None) -> FastAPI:
    """Build the app. Tests pass their own settings and database connection factory."""
    settings = settings or config.load()
    connect = conn_factory or (lambda: mtg_db.connect())
    repo = DbRepo(connect)
    usage_log = DbUsageLog(connect)
    chats = chat_api.Chats(settings, connect)
    stop = threading.Event()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> Iterator[None]:
        try:
            repo.reset_stuck()
        except Exception:  # the app must still start; stuck jobs are retried on the next restart
            log.exception("could not reset stuck jobs at startup")
        if settings.enabled:
            worker = Worker(settings, repo, usage_log, OpenAICompatClient(settings))
            threading.Thread(target=worker.run_forever, args=(stop,), daemon=True, name="llm-worker").start()
        chats.start(stop)
        yield
        stop.set()

    app = FastAPI(title="llm", lifespan=lifespan)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = STATUS_CODES.get(exc.status_code, "internal")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return error_response(exc.status_code, code, message)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        parts = []
        for err in exc.errors():
            where = ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path"))
            parts.append(f"{where}: {err['msg']}" if where else err["msg"])
        return error_response(422, "validation_failed", "; ".join(parts) or "Invalid request.")

    chat_api.add_to(app, chats)

    def card_counts(oracle_ids: list[str]) -> tuple[int, int]:
        """(cards in the request, of those the ones with a current AI result)."""
        cards = repo.load_cards(oracle_ids)
        current = repo.current_card_results([c.oracle_id for c in cards], settings.card_prompt_version)
        done = sum(1 for c in cards if current.get(c.oracle_id) == c.oracle_text_hash)
        return len(oracle_ids), done

    @app.get("/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.post("/jobs/card-pass", status_code=202)
    def queue_card_pass(body: CardPassRequest) -> dict:
        ids = list(dict.fromkeys(body.oracle_ids))
        if not settings.enabled:
            total, done = card_counts(ids)
            return ai_status("off", total, done, settings.off_message)
        cards = repo.load_cards(ids)
        current = repo.current_card_results([c.oracle_id for c in cards], settings.card_prompt_version)
        done = sum(1 for c in cards if current.get(c.oracle_id) == c.oracle_text_hash)
        if done == len(cards) and not body.force:
            return ai_status("ready", len(ids), done)
        # A forced job has its own payload ("force": true), so a queued normal job for the same cards never
        # stands in for it.
        payload = {"deck_version_id": body.deck_version_id, "oracle_ids": ids}
        if body.force:
            payload["force"] = True
        repo.enqueue("card_pass", body.deck_version_id, payload)
        return ai_status("queued", len(ids), done)

    @app.get("/status/{deck_version_id}")
    def get_status(deck_version_id: int) -> dict:
        job = repo.latest_job(deck_version_id, "card_pass")
        ids = list(job.payload["oracle_ids"]) if job else []
        total, done = card_counts(ids) if ids else (0, 0)
        if not settings.enabled:
            return ai_status("off", total, done, settings.off_message)
        if job is None:
            return ai_status("ready", 0, 0)
        return ai_status(JOB_STATE[job.status], total, done, job_message(job))

    @app.post("/jobs/review", status_code=202)
    def queue_review(body: ReviewRequest) -> dict:
        if not settings.enabled:
            return review_response(body.level, "off", message=settings.off_message)
        stored = repo.get_review(body.decklist_hash, body.level, settings.review_prompt_version)
        if stored is not None:
            return review_from_store(body.level, stored)
        repo.enqueue("review", body.deck_version_id, body.model_dump(mode="json"))
        return review_response(body.level, "queued")

    @app.post("/jobs/deck-notes", status_code=202)
    def queue_deck_notes(body: NotesRequest) -> dict:
        payload = body.model_dump(mode="json")
        if not settings.enabled:
            _, notes, _ = deck_notes.plan(payload["analysis"], body.decklist_hash, repo, settings)
            return {"status": "off", "message": settings.off_message, "notes": notes}
        try:
            keyword_proposals.request(payload, settings=settings, repo=repo)
        except Exception:  # queueing proposals must never break the notes
            log.exception("could not queue keyword proposals for decklist %s", body.decklist_hash)
        state, notes = deck_notes.request(payload, settings=settings, repo=repo)
        out = {"status": state, "notes": notes}
        if state == "failed":
            out["message"] = NOTES_FAILED_MESSAGE
        return out

    @app.post("/jobs/suggestion-reason", status_code=202)
    def queue_suggestion_reason(body: ReasonRequest) -> dict:
        return reasons.request(body.model_dump(mode="json"), settings=settings, repo=repo)

    @app.get("/suggestion-reasons/{decklist_hash}")
    def get_suggestion_reasons(decklist_hash: str) -> dict:
        return reasons.state(decklist_hash, settings=settings, repo=repo)

    @app.get("/reviews/{decklist_hash}")
    def get_review(decklist_hash: str, level: Literal["summary", "deep"] = Query(...)) -> dict:
        stored = repo.get_review(decklist_hash, level, settings.review_prompt_version)
        if stored is not None:
            return review_from_store(level, stored)
        job = repo.latest_review_job(decklist_hash, level)
        if job is None:
            raise HTTPException(404, detail="No review has been requested for this deck.")
        if not settings.enabled:
            return review_response(level, "off", message=settings.off_message)
        if job.status == "done":  # finished but nothing stored: treat as a failed run
            return review_response(level, "failed", message=FAILED_MESSAGE)
        return review_response(level, JOB_STATE[job.status], message=job_message(job))

    @app.post("/cards/ai")
    def get_cards_ai(body: CardsRequest) -> dict:
        ids = list(dict.fromkeys(body.oracle_ids))
        cards = repo.load_cards(ids)
        stored = repo.stored_card_tags(ids, settings.card_prompt_version)
        results = []
        for card in cards:
            if card.oracle_id not in stored:
                continue
            stored_hash, tags = stored[card.oracle_id]
            if stored_hash == card.oracle_text_hash:
                results.append(CardAITags.model_validate(tags).model_dump(mode="json"))
        return {"cards": results}

    @app.post("/purge")
    def purge_deck_data(body: PurgeRequest) -> dict:
        jobs, reviews = repo.purge_deck_data(body.deck_version_ids, body.decklist_hashes)
        return {"jobs_deleted": jobs, "reviews_deleted": reviews, "chats_deleted": chats.delete_decks(body.deck_ids)}

    @app.get("/usage")
    def get_usage() -> dict:
        totals = usage_log.month_totals()
        return UsageModel(
            enabled=settings.enabled,
            month=month_start().strftime("%Y-%m"),
            models=settings.models,
            **totals,
        ).model_dump(mode="json")

    return app


def ai_status(state: str, total: int, done: int, message: str | None = None) -> dict:
    return AIStatus(state=state, cards_total=total, cards_done=done, message=message).model_dump(mode="json")


def review_response(level: str, status: str, *, model: str | None = None, sections: list | None = None,
                    created_at: Any = None, message: str | None = None) -> dict:
    return DeckReview(level=level, status=status, model=model, sections=sections,
                      created_at=created_at, message=message).model_dump(mode="json")


def review_from_store(level: str, stored: dict[str, Any]) -> dict:
    return review_response(level, "ready", model=stored["model"], sections=stored["sections"],
                           created_at=stored["created_at"])


def job_message(job: Job) -> str | None:
    if job.status == "failed":
        return FAILED_MESSAGE
    return None


app = create_app()
