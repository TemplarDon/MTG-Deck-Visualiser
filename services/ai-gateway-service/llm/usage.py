"""Token usage log for the AI calls (llm.usage). Information only: there is no spending cap or pricing."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

import psycopg

from llm.types import Usage

PURPOSES = ("card", "escalation", "summary", "deep", "notes", "keywords", "reason", "chat")


def month_start(now: datetime | None = None) -> datetime:
    """First instant of the current UTC month."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def day_start(now: datetime | None = None) -> datetime:
    """First instant of the current UTC day."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


class DbUsageLog:
    """Implements types.UsageLog. Each method opens its own connection from `conn_factory`."""

    def __init__(self, conn_factory: Callable[[], psycopg.Connection]):
        self._conn_factory = conn_factory

    def record(self, purpose: str, model: str, usage: Usage, job_id: int | None) -> None:
        if purpose not in PURPOSES:
            raise ValueError(f"unknown purpose: {purpose}")
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.usage (job_id, purpose, model, input_tokens, cached_tokens, output_tokens) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (job_id, purpose, model, usage.input_tokens, usage.cached_tokens, usage.output_tokens),
            )

    def month_totals(self) -> dict[str, int]:
        """Calls and tokens so far this UTC month."""
        with self._conn_factory() as conn:
            row = conn.execute(
                "SELECT count(*), coalesce(sum(input_tokens), 0), coalesce(sum(output_tokens), 0) "
                "FROM llm.usage WHERE at >= %s",
                (month_start(),),
            ).fetchone()
        return {"calls": int(row[0]), "input_tokens": int(row[1]), "output_tokens": int(row[2])}
