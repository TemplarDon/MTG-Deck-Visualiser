"""Database connection helpers shared by ingest and analysis."""

from __future__ import annotations

import os
import time

import psycopg


def database_url() -> str:
    """DATABASE_URL from the environment (set by docker compose)."""
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL is not set")
    return url


def test_database_url() -> str:
    """TEST_DATABASE_URL for tests: the mtg_test database built by scripts/test-db.sh.

    Inside Compose the default points at the db service as the postgres superuser.
    """
    pw = os.environ.get("POSTGRES_PASSWORD", "dev_postgres")
    return os.environ.get("TEST_DATABASE_URL", f"postgres://postgres:{pw}@db:5432/mtg_test")


def connect(url: str | None = None, retries: int = 30, autocommit: bool = False) -> psycopg.Connection:
    """Open a psycopg 3 connection, retrying for up to `retries` seconds while the database starts."""
    last: Exception | None = None
    for _ in range(retries):
        try:
            return psycopg.connect(url or database_url(), autocommit=autocommit)
        except psycopg.OperationalError as e:  # database not ready yet
            last = e
            time.sleep(1)
    raise RuntimeError(f"could not connect to the database: {last}")
