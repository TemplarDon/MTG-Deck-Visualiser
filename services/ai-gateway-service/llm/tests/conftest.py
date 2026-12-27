"""Shared fixtures for the llm tests."""

from __future__ import annotations

import os

# Every AI setting must come from the environment (no built-in defaults). Tests use these fake values;
# They override whatever Compose passed in from .env.
for _k, _v in {
    "LLM_BASE_URL": "http://fake", "LLM_API_KEY": "test-key",
    "LLM_CARD_MODEL": "test-card-model", "LLM_ESCALATION_MODEL": "test-escalation-model",
    "LLM_SUMMARY_MODEL": "test-summary-model", "LLM_DEEP_MODEL": "test-deep-model",
    "LLM_MAX_OUTPUT_TOKENS": "", "LLM_REASONING_EFFORT": "",
    "LLM_CHAT_MODEL": "", "ANALYSIS_URL": "",      # Compose points this at the live deck service
}.items():
    os.environ[_k] = _v  # always override: tests must never pick up the real key from .env

"""Shared fixtures for the llm tests. Database tests use the mtg_test_llm database (TEST_DATABASE_URL)."""


import dataclasses
import os

import pytest

from mtg_common import db as mtg_db

# The app reads DATABASE_URL when it is built without a connection factory; point it at the test database.
# Always replace it: in the container Compose has already set it to the live database.
os.environ["DATABASE_URL"] = mtg_db.test_database_url()

from llm import config  # noqa: E402  (after the environment setup above)
from llm.config import Settings  # noqa: E402

TEST_URL = mtg_db.test_database_url()


@pytest.fixture
def settings() -> Settings:
    """config/rules/llm.yaml with a fake key and base URL, so the AI counts as switched on."""
    return dataclasses.replace(config.load(), api_key="test-key", base_url="http://fake")


@pytest.fixture
def conn_factory():
    """Opens a new connection to the test database for each call (repo and usage log use it this way)."""
    return lambda: mtg_db.connect(TEST_URL, retries=3)


@pytest.fixture
def db(conn_factory):
    """The test database with empty llm tables. Returns the connection factory."""
    with conn_factory() as conn:
        conn.execute("TRUNCATE llm.jobs, llm.usage, llm.card_llm_tags, llm.deck_reviews, llm.deck_notes, llm.suggestion_reasons, llm.chats, llm.chat_messages RESTART IDENTITY")
    return conn_factory


@pytest.fixture
def two_cards(conn_factory) -> list[tuple[str, str]]:
    """(oracle_id, oracle_text) for two cards in the test card data (fixtures/cards-mini.sql)."""
    with conn_factory() as conn:
        rows = conn.execute(
            "SELECT oracle_id, coalesce(oracle_text, '') FROM card.cards ORDER BY oracle_id LIMIT 2"
        ).fetchall()
    assert len(rows) == 2, "the test database needs fixtures/cards-mini.sql"
    return [(row[0], row[1]) for row in rows]
