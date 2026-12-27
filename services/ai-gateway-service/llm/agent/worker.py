"""The chat worker: claims questions one at a time, runs the agent and saves the answer. Never runs a question twice."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
import psycopg

from llm.agent import catalogue, check, deck_change, gate, loop
from llm.agent.analysis_client import AnalysisClient, OutOfDate
from llm.agent.cards import CardData
from llm.agent.limits import Limits
from llm.agent.names import NameCache
from llm.agent.store import ChatStore, Message
from llm.agent.tools.deck import synergy_average
from llm.config import Settings
from llm.store import DbRepo

log = logging.getLogger("llm.chat")

IDLE_SECONDS = 0.5
SAVE_WAITS = (1, 3, 10)          # seconds after each failed try to save an answer
STALE_CHECK_SECONDS = 30
OUT_OF_DATE = "The deck has changed since you opened it. Reload the page and try again."
NO_DECK = "The deck could not be read just now. Try again in a minute."
FAILED = "Something went wrong. Try again."


def provider_for(settings: Settings, model: str) -> loop.Provider:
    return loop.Provider(settings.base_url, settings.api_key, model, settings.reasoning_effort)


class ChatWorker:
    """`provider` and `analysis_transport` are for tests, which pass a fake AI and a fake deck service."""

    def __init__(self, settings: Settings, conn_factory: Callable[[], psycopg.Connection], limits: Limits, *,
                 provider: Any = None, note_provider: Any = None, analysis_transport: httpx.BaseTransport | None = None):
        self.settings, self.limits = settings, limits
        self.store = ChatStore(conn_factory)
        self._repo = DbRepo(conn_factory)
        self._cards, self._names = CardData(conn_factory), NameCache(conn_factory)
        self._catalogue = catalogue.load()
        self._provider = provider or provider_for(settings, settings.chat_model)
        self._note_model = settings.models["summary"]      # writing notes is a simpler job, for the cheaper model
        self._note_provider = note_provider or provider_for(settings, self._note_model)
        self._transport = analysis_transport

    def run_forever(self, stop_event: threading.Event) -> None:
        started, next_check = False, 0.0
        while not stop_event.is_set():
            worked = False
            try:
                if not started:
                    self.store.interrupt_running()
                    started = True
                if time.monotonic() >= next_check:
                    self.store.end_stale()
                    next_check = time.monotonic() + STALE_CHECK_SECONDS
                worked = self.process_next()
            except Exception as e:  # the database may be down for a moment; keep the thread alive
                log.warning("chat worker: %s; trying again", type(e).__name__)
                stop_event.wait(IDLE_SECONDS * 4)
            if not worked:
                stop_event.wait(IDLE_SECONDS)

    def process_next(self) -> bool:
        """Claim and answer one question. False when none was waiting."""
        message = self.store.claim()
        if message is None:
            return False
        began = time.monotonic()
        try:
            status, fields = self._answer(message)
        except Exception as e:  # not the traceback: it can hold the question
            log.error("chat message %s failed: %s", message.id, type(e).__name__)
            status, fields = "failed", {"error": FAILED}
        saved = self._save(message, status, fields)
        log.info("chat message %s: %s in %.1f s%s", message.id, status, time.monotonic() - began, "" if saved else ", not saved")
        if saved and status == "done":
            self._compact(message)
        return True

    def _compact(self, message: Message) -> None:
        """Once enough turns have finished, folds the older ones into the conversation's notes. The answer is already on
        the page. If this fails the turns stay as they are, and it is tried after the next answer."""
        try:
            due = self.store.to_compact(message.chat_id, self.limits)
            if due is None:
                return
            memory = loop.take_notes(due.memory, due.turns, self._note_provider, lambda t: self._quietly(
                message, None, self.store.record_tokens, message.id, self._note_model, t.input, t.cached, t.output))
            self.store.save_memory(due, memory)
        except Exception as e:
            log.warning("chat message %s: no notes made: %s", message.id, type(e).__name__)

    def _save(self, message: Message, status: str, fields: dict[str, Any]) -> bool:
        """Tries a few times: the answer is paid for. Saving twice is harmless, because only a running message is changed."""
        for wait in SAVE_WAITS:
            try:
                return self.store.finish(message.id, status, model=self.settings.chat_model,
                                         prompt_version=loop.PROMPT_VERSION, **fields)
            except psycopg.Error as e:
                log.error("chat message %s: could not save: %s", message.id, type(e).__name__)
                time.sleep(wait)
        return False

    def _answer(self, message: Message) -> tuple[str, dict[str, Any]]:
        """(status, what to save)."""
        client = AnalysisClient(self.settings.analysis_url, message.scope, self._transport)
        try:
            try:
                analysis = client.analysis()
            except OutOfDate:
                return "failed", {"error": OUT_OF_DATE}
            except Exception as e:
                log.warning("chat message %s: no analysis: %s", message.id, type(e).__name__)
                return "failed", {"error": NO_DECK}
            run = gate.Run(
                scope=message.scope, analysis=analysis, client=client, cards=self._cards, index=self._names.get(),
                catalogue=self._catalogue, limits=self.limits,
                summary=lambda: self._summary(message.scope.decklist_hash),
                notes=lambda: self._notes(message.scope.decklist_hash),
                stopped=lambda: self._quietly(message, False, self.store.should_stop, message.id),
                on_step=lambda steps: self._quietly(message, None, self.store.save_steps, message.id, steps))
            state = deck_change.state_of(analysis, synergy_average(run))
            self.store.save_deck_state(message, state, deck_change.compare(self.store.deck_state(message.chat_id), state))
            memory, turns, run.deck_changes = self.store.history(message, self.limits)
            try:
                answer = loop.ask(run, message.question, turns, self._provider,
                                  lambda t: self._quietly(message, None, self.store.record_tokens, message.id,
                                                          self.settings.chat_model, t.input, t.cached, t.output), memory)
            except gate.Stopped:
                return "stopped", {}
            except loop.ChatFailed as e:
                log.warning("chat message %s: %s", message.id, self._without_key(e.detail))
                return "failed", {"error": str(e)}
            cards, notes, changes = check.finish(run, answer)
            return "done", {"answer": answer.text, "cards": cards, "notes": notes, "changes": changes}
        finally:
            client.close()

    def _summary(self, decklist_hash: str) -> list[dict] | None:
        stored = self._repo.get_review(decklist_hash, "summary", self.settings.review_prompt_version)
        return stored["sections"] if stored else None

    def _notes(self, decklist_hash: str) -> dict[str, str]:
        stored = self._repo.deck_notes(decklist_hash, self.settings.note_prompt_version)
        return {i: n["note"] for i, n in stored.items()}

    def _without_key(self, text: str) -> str:
        return text.replace(self.settings.api_key, "[key]") if self.settings.api_key else text

    @staticmethod
    def _quietly(message: Message, otherwise: Any, work: Callable, *args: Any) -> Any:
        """A database hiccup while saving progress must not lose an answer that is being paid for."""
        try:
            return work(*args)
        except psycopg.Error as e:
            log.error("chat message %s: %s failed: %s", message.id, work.__name__, type(e).__name__)
            return otherwise
