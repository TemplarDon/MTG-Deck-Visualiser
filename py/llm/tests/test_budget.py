"""Spend cap and cost maths, against the mtg_test_llm database."""

from __future__ import annotations

import dataclasses

import pytest

from llm.budget import DbBudget, call_cost
from llm.config import Price
from llm.types import BudgetExceeded, Usage


def insert_spend(conn_factory, usd: float, at: str | None = None) -> None:
    """Put a past call in llm.usage. `at` defaults to now."""
    with conn_factory() as conn:
        conn.execute(
            "INSERT INTO llm.usage (purpose, model, cost_usd, at) VALUES ('card', 'gpt-6-luna', %s, "
            "coalesce(%s::timestamptz, now()))",
            (usd, at),
        )


def budget_with_cap(conn_factory, settings, cap: float) -> DbBudget:
    return DbBudget(conn_factory, dataclasses.replace(settings, monthly_cap_usd=cap))


def test_cost_of_a_known_model(db, settings):
    usage = Usage(input_tokens=1_000_000, cached_tokens=200_000, output_tokens=100_000)

    cost = DbBudget(db, settings).record("card", "gpt-6-luna", usage, job_id=None)

    # 800,000 uncached at $0.10, 200,000 cached at $0.01, 100,000 output at $0.50 per million
    assert cost == pytest.approx(0.132)
    with db() as conn:
        row = conn.execute("SELECT purpose, model, input_tokens, cached_tokens, output_tokens, cost_usd "
                           "FROM llm.usage").fetchone()
    assert row[0] == "card"
    assert row[1] == "gpt-6-luna"
    assert (row[2], row[3], row[4]) == (1_000_000, 200_000, 100_000)
    assert float(row[5]) == pytest.approx(0.132)


def test_unknown_model_is_costed_at_the_unknown_price(settings):
    usage = Usage(input_tokens=1_000_000, cached_tokens=0, output_tokens=0)

    assert call_cost(settings, "some-local-model", usage) == pytest.approx(5.0)
    assert call_cost(settings, "some-local-model", Usage(0, 0, 1_000_000)) == pytest.approx(30.0)


def test_free_model_costs_nothing(settings):
    free = dataclasses.replace(settings, prices={**settings.prices, "local": Price(0, 0, 0)})

    assert call_cost(free, "local", Usage(5_000_000, 0, 5_000_000)) == 0


def test_month_spend_counts_only_this_month(db, settings):
    insert_spend(db, 1.25)
    insert_spend(db, 4.0, at="2001-01-15T12:00:00Z")  # a past month

    budget = DbBudget(db, settings)

    assert budget.month_spend() == pytest.approx(1.25)
    assert budget.month_usage() == (pytest.approx(1.25), 1)


def test_deep_check_stops_at_80_percent_of_the_cap(db, settings):
    budget = budget_with_cap(db, settings, cap=10.0)
    insert_spend(db, 8.0)

    with pytest.raises(BudgetExceeded):
        budget.check("deep")
    with pytest.raises(BudgetExceeded):
        budget.check("escalation")
    budget.check("card")
    budget.check("summary")


def test_deep_check_passes_just_under_80_percent(db, settings):
    budget = budget_with_cap(db, settings, cap=10.0)
    insert_spend(db, 7.9)

    budget.check("deep")


def test_card_check_stops_only_at_the_full_cap(db, settings):
    budget = budget_with_cap(db, settings, cap=10.0)
    insert_spend(db, 9.99)
    budget.check("card")

    insert_spend(db, 0.01)
    with pytest.raises(BudgetExceeded):
        budget.check("card")
    with pytest.raises(BudgetExceeded):
        budget.check("summary")


def test_record_rejects_an_unknown_purpose(db, settings):
    with pytest.raises(ValueError):
        DbBudget(db, settings).record("chat", "gpt-6-luna", Usage(1, 0, 1), job_id=None)
