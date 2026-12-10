"""Shared fixtures for the llm tests. Database tests use the mtg_test_llm database (TEST_DATABASE_URL)."""

from __future__ import annotations

import dataclasses
import os

import pytest

from mtg_common import db as mtg_db

# The app reads DATABASE_URL when it is built without a connection factory; point it at the test database.
os.environ.setdefault("DATABASE_URL", mtg_db.test_database_url())

from llm import config  # noqa: E402  (after the environment setup above)
from llm.config import Settings  # noqa: E402

TEST_URL = mtg_db.test_database_url()


@pytest.fixture
def settings() -> Settings:
    """rules/llm.yaml with a fake key and base URL, so the AI counts as switched on."""
    return dataclasses.replace(config.load(), api_key="test-key", base_url="http://fake")


@pytest.fixture
def conn_factory():
    """Opens a new connection to the test database for each call (repo and budget use it this way)."""
    return lambda: mtg_db.connect(TEST_URL, retries=3)


@pytest.fixture
def db(conn_factory):
    """The test database with empty llm tables. Returns the connection factory."""
    with conn_factory() as conn:
        conn.execute("TRUNCATE llm.jobs, llm.usage, llm.card_llm_tags, llm.deck_reviews RESTART IDENTITY")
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
