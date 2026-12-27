"""The chat's endpoints, and starting its worker. Called only by the hub, which checks that the deck exists.

Chat must never take the other AI features down with it. The AI SDK is only loaded when the worker starts, and a missing SDK,
setting or table turns the chat off with a message.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from importlib.util import find_spec
from typing import Any

import psycopg
from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse, Response
from pydantic import BaseModel, Field

from llm.agent import limits as limits_module
from llm.agent.scope import Scope
from llm.agent.store import Busy, ChatStore, LimitReached, NotFound
from llm.config import Settings
from mtg_common.analysis_models import Intent

log = logging.getLogger("llm.chat")

LONGEST_QUESTION = 2000
TABLES_WAIT_SECONDS = 30
NO_TABLES = "Chat is off: the database has not been updated for it yet."
LIMIT = {"day": "Today's messages are used up. They start again at midnight UTC.",
         "month": "This month's messages are used up. They start again on the first."}


class ChatError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message


class ChatQuestion(BaseModel):
    question: str
    trial_add: list[str] = Field(max_length=100)
    trial_cut: list[str] = Field(max_length=100)
    deck_version_id: int
    decklist_hash: str
    deck_name: str
    intent: Intent
    extra_turn_threshold: int = Field(ge=1)


class Chats:
    def __init__(self, settings: Settings, conn_factory: Callable[[], psycopg.Connection]):
        self.settings, self._conn_factory = settings, conn_factory
        self.store = ChatStore(conn_factory)
        self.limits = limits_module.load()
        self._tables = False
        self._off = self._missing()

    def _missing(self) -> str | None:
        if not self.settings.enabled:
            return self.settings.off_message
        if not self.settings.analysis_url:
            return "Chat is off: ANALYSIS_URL is not set for ai-gateway-service."
        if find_spec("pydantic_ai") is None:
            return "Chat is off: ai-gateway-service has to be rebuilt for it."
        return None

    def has_tables(self) -> bool:
        if not self._tables:
            with self._conn_factory() as conn:
                self._tables = conn.execute("SELECT to_regclass('llm.chat_messages') IS NOT NULL").fetchone()[0]
        return self._tables

    def off(self) -> str | None:
        """Why no question can be asked. None when the chat is on."""
        return self._off or (None if self.has_tables() else NO_TABLES)

    # ---- worker ----

    def start(self, stop: threading.Event) -> None:
        if self._off is None:
            threading.Thread(target=self._run, args=(stop,), daemon=True, name="chat-worker").start()

    def _run(self, stop: threading.Event) -> None:
        while not stop.is_set():
            try:
                if self.has_tables():
                    break
            except psycopg.Error as e:
                log.warning("chat: database not ready: %s", type(e).__name__)
            stop.wait(TABLES_WAIT_SECONDS)
        try:
            from llm.agent.worker import ChatWorker   # loads the AI SDK
            worker = ChatWorker(self.settings, self._conn_factory, self.limits)
        except Exception:
            log.exception("the chat could not start")
            self._off = "Chat is off: it could not start. The log of ai-gateway-service says why."
            return
        worker.run_forever(stop)

    # ---- for the page ----

    def list(self, deck_id: int) -> dict[str, Any]:
        out: dict[str, Any] = {"status": "on", "daily_limit": self.limits.daily_messages, "left": 0, "chats": []}
        message = self.off()
        if self.has_tables():
            day, month = self.store.used()
            left = {"month": self.limits.monthly_messages - month, "day": self.limits.daily_messages - day}
            out["left"] = max(0, min(left.values()))
            out["chats"] = self.store.chats(deck_id)
            if message is None and out["left"] == 0:
                out["message"] = LIMIT[next(period for period, n in left.items() if n <= 0)]
        if message:
            out.update(status="off", message=message, left=0)
        return out

    def chat(self, deck_id: int, chat_id: int) -> dict[str, Any]:
        self._need_tables()
        chat = _present(self.store.chat(deck_id, chat_id))
        chat["messages"] = [{**_present(m), "cards": [_present(c) for c in m["cards"]], "steps": [_present(s) for s in m["steps"]]}
                            for m in chat["messages"]]
        return chat

    def send(self, deck_id: int, body: ChatQuestion, chat_id: int | None = None) -> dict[str, Any]:
        if message := self.off():
            raise ChatError(409, "chat_off", message)
        question = body.question.replace("\0", "").strip()
        if not question:
            raise ChatError(422, "validation_failed", "Write a question first.")
        if len(question) > LONGEST_QUESTION:
            raise ChatError(422, "validation_failed", f"Keep the question under {LONGEST_QUESTION:,} characters.")
        scope = Scope(0, deck_id, body.deck_version_id, body.decklist_hash, body.deck_name, body.intent,
                      body.extra_turn_threshold, tuple(body.trial_add), tuple(body.trial_cut))
        try:
            chat_id, _ = self.store.send(scope, question, self.limits, chat_id)
        except Busy:
            raise ChatError(409, "chat_busy", "This deck already has a question in progress. Wait for it, or stop it.") from None
        except LimitReached as e:
            raise ChatError(429, "chat_limit", LIMIT[e.period]) from None
        return self.chat(deck_id, chat_id)

    def stop(self, deck_id: int, chat_id: int) -> dict[str, Any]:
        self._need_tables()
        self.store.stop(deck_id, chat_id)
        return self.chat(deck_id, chat_id)

    def delete(self, deck_id: int, chat_id: int) -> None:
        self._need_tables()
        self.store.delete_chat(deck_id, chat_id)

    def delete_decks(self, deck_ids: list[int]) -> int:
        return self.store.delete_decks(deck_ids) if deck_ids and self.has_tables() else 0

    def _need_tables(self) -> None:
        if not self.has_tables():
            raise NotFound


def _present(row: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in row.items() if v is not None}


def add_to(app: FastAPI, chats: Chats) -> None:
    routes = APIRouter(prefix="/decks/{deck_id}/chats")

    @app.exception_handler(ChatError)
    async def refused(_request: Request, e: ChatError) -> JSONResponse:
        return _error(e.status, e.code, e.message)

    @app.exception_handler(NotFound)
    async def not_found(_request: Request, _e: NotFound) -> JSONResponse:
        return _error(404, "not_found", "Conversation not found.")

    @routes.get("")
    def list_chats(deck_id: int) -> dict:
        return chats.list(deck_id)

    @routes.post("", status_code=202)
    def start_chat(deck_id: int, body: ChatQuestion) -> dict:
        return chats.send(deck_id, body)

    @routes.get("/{chat_id}")
    def get_chat(deck_id: int, chat_id: int) -> dict:
        return chats.chat(deck_id, chat_id)

    @routes.post("/{chat_id}/messages", status_code=202)
    def send_message(deck_id: int, chat_id: int, body: ChatQuestion) -> dict:
        return chats.send(deck_id, body, chat_id)

    @routes.post("/{chat_id}/stop")
    def stop_chat(deck_id: int, chat_id: int) -> dict:
        return chats.stop(deck_id, chat_id)

    @routes.delete("/{chat_id}", status_code=204)
    def delete_chat(deck_id: int, chat_id: int) -> Response:
        chats.delete(deck_id, chat_id)
        return Response(status_code=204)

    app.include_router(routes)


def _error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})
