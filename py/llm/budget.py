"""Monthly spend cap for the AI calls, kept in llm.usage. Costs come from rules/llm.yaml prices."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, timezone

import psycopg

from llm.config import Settings
from llm.types import BudgetExceeded, Usage

# Calls that are allowed to stop earlier, at expensive_stop_ratio of the cap, so cheap passes keep running.
EXPENSIVE_PURPOSES = ("escalation", "deep")
PER_MILLION = 1_000_000


def month_start(now: datetime | None = None) -> datetime:
    """First instant of the current UTC month."""
    now = now or datetime.now(timezone.utc)
    return now.astimezone(timezone.utc).replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def call_cost(settings: Settings, model: str, usage: Usage) -> float:
    """USD cost of one call: uncached input, cached input and output, priced per 1M tokens."""
    price = settings.price(model)
    uncached = usage.input_tokens - usage.cached_tokens
    cost = (uncached * price.input + usage.cached_tokens * price.cached_input
            + usage.output_tokens * price.output) / PER_MILLION
    return round(cost, 6)


class DbBudget:
    """Implements types.Budget. Each method opens its own connection from `conn_factory`."""

    def __init__(self, conn_factory: Callable[[], psycopg.Connection], settings: Settings):
        self._conn_factory = conn_factory
        self._settings = settings

    def month_usage(self) -> tuple[float, int]:
        """(USD spent, number of calls) so far this UTC month."""
        with self._conn_factory() as conn:
            row = conn.execute(
                "SELECT coalesce(sum(cost_usd), 0), count(*) FROM llm.usage WHERE at >= %s",
                (month_start(),),
            ).fetchone()
        return float(row[0]), int(row[1])

    def month_spend(self) -> float:
        return self.month_usage()[0]

    def check(self, purpose: str) -> None:
        """Raise BudgetExceeded when a call for this purpose must not be made now."""
        cap = self._settings.monthly_cap_usd
        spend = self.month_spend()
        if spend >= cap:
            raise BudgetExceeded(f"The monthly AI budget of ${cap:.2f} is used up.")
        if purpose in EXPENSIVE_PURPOSES:
            stop_at = cap * self._settings.expensive_stop_ratio
            if spend >= stop_at:
                raise BudgetExceeded(f"The {purpose} checks stop at ${stop_at:.2f} of the monthly budget.")

    def record(self, purpose: str, model: str, usage: Usage, job_id: int | None) -> float:
        """Store one call in llm.usage and return its cost in USD."""
        if purpose not in ("card", "escalation", "summary", "deep"):
            raise ValueError(f"unknown purpose: {purpose}")
        cost = call_cost(self._settings, model, usage)
        with self._conn_factory() as conn:
            conn.execute(
                "INSERT INTO llm.usage (job_id, purpose, model, input_tokens, cached_tokens, output_tokens, cost_usd) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (job_id, purpose, model, usage.input_tokens, usage.cached_tokens, usage.output_tokens, cost),
            )
        return cost
