"""Conversations and messages in the database (llm.chats, llm.chat_messages), and the message limits.

A message row is its own queue entry: queued, running, then done, failed or stopped. No message is ever run twice,
because each run costs money. Every read and write for a page takes the deck, so a conversation can't be reached from another.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import Any

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from llm.agent.context import Turn
from llm.agent.limits import Limits
from llm.agent.memory import Memory
from llm.agent.scope import Scope
from llm.usage import day_start, month_start
from mtg_common.analysis_models import Intent

TITLE_LENGTH = 80
STUCK_AFTER = "3 minutes"        # a message gets 90 seconds, so this one's worker is gone
TOO_OLD = "10 minutes"           # a question this old should not start by surprise
INTERRUPTED = "Interrupted. Try again."

_SHOWN = """id, question, deck_change, status, steps, answer, cards, changes, error, model, deck_version_id, created_at, finished_at"""


class NotFound(Exception):
    """No such conversation on this deck."""


class Busy(Exception):
    """This deck already has a question in progress."""


class LimitReached(Exception):
    """Everyone's messages for the day or month are used. `period` is "day" or "month"."""

    def __init__(self, period: str):
        super().__init__(period)
        self.period = period


@dataclass(frozen=True)
class Message:
    """A claimed question."""
    id: int
    chat_id: int
    scope: Scope
    question: str


@dataclass(frozen=True)
class Compaction:
    """Turns to fold into a conversation's notes."""
    chat_id: int
    memory: Memory | None
    turns: list[Turn]
    since: int          # the last message the notes cover now
    through: int        # and will cover


def _scope_json(scope: Scope) -> Jsonb:
    return Jsonb({**asdict(scope), "intent": scope.intent.model_dump(mode="json")})


def _scope(data: dict[str, Any], message_id: int) -> Scope:
    return Scope(**{**data, "message_id": message_id, "intent": Intent.model_validate(data["intent"]),
                    "trial_add": tuple(data["trial_add"]), "trial_cut": tuple(data["trial_cut"])})


def title_of(question: str) -> str:
    line = " ".join(question.split())
    return line if len(line) <= TITLE_LENGTH else line[:TITLE_LENGTH - 1].rstrip() + "\u2026"


class ChatStore:
    def __init__(self, conn_factory: Callable[[], psycopg.Connection]):
        self._conn_factory = conn_factory

    # ---- for the page ----

    def send(self, scope: Scope, question: str, limits: Limits, chat_id: int | None = None) -> tuple[int, int]:
        """Save a question, in a new conversation when chat_id is None. Returns (chat_id, message_id)."""
        with self._conn_factory() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext('llm.chat'))")   # so two can't take the last message
            if chat_id is not None and conn.execute(
                    "SELECT 1 FROM llm.chats WHERE id = %s AND deck_id = %s", (chat_id, scope.deck_id)).fetchone() is None:
                raise NotFound
            if conn.execute("SELECT 1 FROM llm.chat_messages WHERE deck_id = %s AND status IN ('queued', 'running')",
                            (scope.deck_id,)).fetchone():
                raise Busy
            day, month = self._used(conn)
            if month >= limits.monthly_messages:
                raise LimitReached("month")
            if day >= limits.daily_messages:
                raise LimitReached("day")
            if chat_id is None:
                chat_id = conn.execute("INSERT INTO llm.chats (deck_id, title) VALUES (%s, %s) RETURNING id",
                                       (scope.deck_id, title_of(question))).fetchone()[0]
            else:
                conn.execute("UPDATE llm.chats SET updated_at = now() WHERE id = %s", (chat_id,))
            message_id = conn.execute(
                "INSERT INTO llm.chat_messages (chat_id, deck_id, deck_version_id, scope, question) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (chat_id, scope.deck_id, scope.deck_version_id, _scope_json(scope), question)).fetchone()[0]
        return chat_id, message_id

    def used(self) -> tuple[int, int]:
        """Messages used this UTC (day, month)."""
        with self._conn_factory() as conn:
            return self._used(conn)

    @staticmethod
    def _used(conn: psycopg.Connection) -> tuple[int, int]:
        """A message counts once it has made an AI call, or while it waits or runs. Counted from the token log, so
        deleting a conversation gives nothing back."""
        day, month = (conn.execute(
            "SELECT count(*) FROM (SELECT chat_message_id FROM llm.usage WHERE purpose = 'chat' AND at >= %s "
            "UNION SELECT id FROM llm.chat_messages WHERE status IN ('queued', 'running')) m", (start,)).fetchone()[0]
            for start in (day_start(), month_start()))
        return day, month

    def chats(self, deck_id: int) -> list[dict[str, Any]]:
        with self._conn_factory() as conn:
            return conn.cursor(row_factory=dict_row).execute(
                "SELECT c.id, c.title, c.created_at, c.updated_at, "
                "(SELECT count(*) FROM llm.chat_messages m WHERE m.chat_id = c.id) AS messages, "
                "EXISTS (SELECT 1 FROM llm.chat_messages m WHERE m.chat_id = c.id AND m.status IN ('queued', 'running')) AS in_progress "
                "FROM llm.chats c WHERE deck_id = %s ORDER BY updated_at DESC, id DESC", (deck_id,)).fetchall()

    def chat(self, deck_id: int, chat_id: int) -> dict[str, Any]:
        """One conversation with its messages, oldest first."""
        with self._conn_factory() as conn, conn.cursor(row_factory=dict_row) as cur:
            chat = cur.execute("SELECT id, title, memory, created_at, updated_at FROM llm.chats WHERE id = %s AND deck_id = %s",
                               (chat_id, deck_id)).fetchone()
            if chat is None:
                raise NotFound
            messages = cur.execute(f"SELECT {_SHOWN} FROM llm.chat_messages WHERE chat_id = %s ORDER BY id", (chat_id,)).fetchall()
        return {**chat, "messages": messages}

    def stop(self, deck_id: int, chat_id: int) -> bool:
        """Stop the question in progress. One that is still waiting ends at once. False when there was none."""
        with self._conn_factory() as conn:
            return conn.execute(
                "UPDATE llm.chat_messages SET stop_requested = true, "
                "finished_at = CASE WHEN status = 'queued' THEN now() END, "
                "status = CASE WHEN status = 'queued' THEN 'stopped' ELSE status END "
                "WHERE chat_id = %s AND deck_id = %s AND status IN ('queued', 'running')", (chat_id, deck_id)).rowcount > 0

    def delete_chat(self, deck_id: int, chat_id: int) -> None:
        with self._conn_factory() as conn:
            if conn.execute("DELETE FROM llm.chats WHERE id = %s AND deck_id = %s", (chat_id, deck_id)).rowcount == 0:
                raise NotFound

    def delete_decks(self, deck_ids: list[int]) -> int:
        """Delete every conversation of deleted decks. Returns how many."""
        with self._conn_factory() as conn:
            return conn.execute("DELETE FROM llm.chats WHERE deck_id = ANY(%s)", (list(deck_ids),)).rowcount

    # ---- for the worker ----

    def interrupt_running(self) -> int:
        """At startup: a message that was running when the gateway stopped is never run again."""
        with self._conn_factory() as conn:
            return conn.execute("UPDATE llm.chat_messages SET status = 'failed', error = %s, finished_at = now() "
                                "WHERE status = 'running'", (INTERRUPTED,)).rowcount

    def end_stale(self) -> int:
        """Ends messages whose worker is gone, and questions that waited too long."""
        with self._conn_factory() as conn:
            return conn.execute(
                "UPDATE llm.chat_messages SET status = 'failed', finished_at = now(), "
                "error = CASE WHEN status = 'running' THEN %s ELSE 'This waited too long and was not started. Try again.' END "
                "WHERE (status = 'running' AND started_at < now() - %s::interval) "
                "OR (status = 'queued' AND created_at < now() - %s::interval)",
                (INTERRUPTED, STUCK_AFTER, TOO_OLD)).rowcount

    def claim(self) -> Message | None:
        """The question that has waited longest, now running."""
        with self._conn_factory() as conn:
            row = conn.execute(
                "UPDATE llm.chat_messages SET status = 'running', started_at = now() WHERE id = ("
                "SELECT id FROM llm.chat_messages WHERE status = 'queued' ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED) "
                "RETURNING id, chat_id, scope, question").fetchone()
        return None if row is None else Message(row[0], row[1], _scope(row[2], row[0]), row[3])

    def deck_state(self, chat_id: int) -> dict | None:
        """The deck as it was at the last question that read it."""
        with self._conn_factory() as conn:
            row = conn.execute("SELECT deck_state FROM llm.chats WHERE id = %s", (chat_id,)).fetchone()
        return row[0] if row else None

    def save_deck_state(self, message: Message, state: dict, change: dict | None) -> None:
        """Together, so a change is noted once."""
        with self._conn_factory() as conn:
            conn.execute("UPDATE llm.chats SET deck_state = %s WHERE id = %s", (Jsonb(state), message.chat_id))
            if change:
                conn.execute("UPDATE llm.chat_messages SET deck_change = %s WHERE id = %s", (Jsonb(change), message.id))

    def history(self, message: Message, limits: Limits) -> tuple[Memory | None, list[Turn], list[dict]]:
        """The notes on older turns, the finished turns after them, oldest first, and deck changes since the last one
        (this message's own included)."""
        memory, _, turns, changes = self._past(message.chat_id, message.id)
        # More than this only when making the notes keeps failing.
        return memory, [t for _, t in turns][-2 * limits.compact_at_turns:], changes

    def to_compact(self, chat_id: int, limits: Limits) -> Compaction | None:
        """The turns to fold into the notes, once there are enough of them."""
        memory, through, turns, _ = self._past(chat_id)
        if len(turns) < limits.compact_at_turns:
            return None
        old = turns[:-limits.recent_turns]
        return Compaction(chat_id, memory, [t for _, t in old], since=through, through=old[-1][0])

    def save_memory(self, done: Compaction, memory: Memory) -> bool:
        with self._conn_factory() as conn:
            return conn.execute("UPDATE llm.chats SET memory = %s, memory_through = %s WHERE id = %s AND memory_through = %s",
                                (Jsonb(memory.model_dump()), done.through, done.chat_id, done.since)).rowcount > 0

    def _past(self, chat_id: int, upto: int | None = None) -> tuple[Memory | None, int, list[tuple[int, Turn]], list[dict]]:
        with self._conn_factory() as conn:
            chat = conn.execute("SELECT memory, memory_through FROM llm.chats WHERE id = %s", (chat_id,)).fetchone()
            if chat is None:
                return None, 0, [], []
            rows = conn.execute(
                "SELECT id, status, question, answer, cards, deck_change FROM llm.chat_messages "
                "WHERE chat_id = %s AND id > %s AND (%s::bigint IS NULL OR id <= %s) ORDER BY id",
                (chat_id, chat[1], upto, upto)).fetchall()
        turns, changes = [], []
        for message_id, status, question, answer, cards, change in rows:
            changes += [change] if change else []
            if status == "done":   # a change first met by a failed question moves on to the next finished one
                turns.append((message_id, Turn(question, answer, cards, changes)))
                changes = []
        return Memory.model_validate(chat[0]) if chat[0] else None, chat[1], turns, changes

    def should_stop(self, message_id: int) -> bool:
        """Also when the conversation or deck was deleted, or the message was ended by someone else."""
        with self._conn_factory() as conn:
            row = conn.execute("SELECT stop_requested OR status <> 'running' FROM llm.chat_messages WHERE id = %s",
                               (message_id,)).fetchone()
        return row is None or row[0]

    def save_steps(self, message_id: int, steps: list[dict]) -> None:
        with self._conn_factory() as conn:
            conn.execute("UPDATE llm.chat_messages SET steps = %s WHERE id = %s AND status = 'running'",
                         (Jsonb(steps), message_id))

    def record_tokens(self, message_id: int, model: str, input_tokens: int, cached: int, output: int) -> None:
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.usage (purpose, model, input_tokens, cached_tokens, output_tokens, chat_message_id) "
                "VALUES ('chat', %s, %s, %s, %s, %s)", (model, input_tokens, cached, output, message_id))

    def finish(self, message_id: int, status: str, *, model: str, prompt_version: str, error: str | None = None,
               answer: str | None = None, cards: list[dict] | None = None, notes: list[dict] | None = None,
               changes: dict | None = None) -> bool:
        """Ends a running message. False when it was deleted or ended meanwhile; then nothing is saved."""
        with self._conn_factory() as conn:
            return conn.execute(
                "UPDATE llm.chat_messages SET status = %s, error = %s, answer = %s, cards = %s, notes = %s, changes = %s, "
                "model = %s, prompt_version = %s, finished_at = now() WHERE id = %s AND status = 'running'",
                (status, error, answer, Jsonb(cards or []), Jsonb(notes or []), Jsonb(changes) if changes else None,
                 model, prompt_version, message_id)).rowcount > 0
