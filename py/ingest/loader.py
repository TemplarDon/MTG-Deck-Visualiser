"""Staging, validation and swap for the card.* tables.

Each load_* function does the same thing for its table group:
  1. create card.<t>_staging for each live table <t> in the group
  2. COPY the rows into the staging tables
  3. validate the staged rows (ValidationError if they look wrong)
  4. swap: TRUNCATE the live tables, copy the staging rows in, record card.data_versions, drop staging

Steps 1 to 4 run in one transaction. Any failure rolls it back, so the live tables keep their old rows.
Functions here take a psycopg connection; they never open one.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Callable

from psycopg import Connection

from ingest import scryfall, spellbook


class ValidationError(Exception):
    """A staged load did not pass its checks. The live tables were not changed."""


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def _check(cond: bool, message: str) -> None:
    if not cond:
        raise ValidationError(message)


def _copy_sql(table: str, columns: list) -> str:
    cols = ", ".join(columns)
    return f"COPY card.{table}_staging ({cols}) FROM STDIN"


def _count(conn: Connection, table: str) -> int:
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def _scalar(conn: Connection, sql: str) -> int:
    return conn.execute(sql).fetchone()[0]


def _create_staging(conn: Connection, table: str) -> None:
    conn.execute(f"DROP TABLE IF EXISTS card.{table}_staging")
    conn.execute(f"CREATE TABLE card.{table}_staging (LIKE card.{table} INCLUDING DEFAULTS)")


def _drop_staging(conn: Connection, tables: list) -> None:
    for t in tables:
        conn.execute(f"DROP TABLE IF EXISTS card.{t}_staging")


def _swap(conn: Connection, tables: list, source: str, bulk_updated_at: str, records: int) -> None:
    """Replace the live rows of every table in the group. Caller handles rollback on error."""
    conn.execute("TRUNCATE " + ", ".join(f"card.{t}" for t in tables))
    for t in tables:
        conn.execute(f"INSERT INTO card.{t} SELECT * FROM card.{t}_staging")
    _drop_staging(conn, tables)
    conn.execute(
        """INSERT INTO card.data_versions (source, bulk_updated_at, records, loaded_at)
           VALUES (%s, %s, %s, now())
           ON CONFLICT (source) DO UPDATE SET bulk_updated_at = EXCLUDED.bulk_updated_at,
             records = EXCLUDED.records, loaded_at = EXCLUDED.loaded_at""",
        (source, bulk_updated_at, records),
    )
    conn.commit()


def _load_group(
    conn: Connection,
    tables: list,
    fill: Callable[[Connection], dict],
    validate: Callable[[Connection], None],
    source: str,
    bulk_updated_at: str,
) -> dict:
    """Stage, validate and swap one table group. Returns the counts from fill()."""
    try:
        for t in tables:
            _create_staging(conn, t)
        counts = fill(conn)
        validate(conn)
        _swap(conn, tables, source, bulk_updated_at, next(iter(counts.values())))
    except Exception:
        conn.rollback()
        _drop_staging(conn, tables)
        conn.commit()
        raise
    return counts


# --- cards (oracle_cards) -------------------------------------------------------------------

def _fill_cards(conn: Connection, path: Path) -> dict:
    """COPY cards, then names. One connection runs one COPY at a time, so name rows are buffered."""
    seen_oracle: set = set()
    seen_names: set = set()
    name_buf: list = []
    n_cards = n_gc = 0
    with conn.cursor() as cur, cur.copy(_copy_sql("cards", scryfall.CARD_COLUMNS)) as copy:
        for c in scryfall.iter_records(path):
            if not scryfall.is_deck_card(c):
                continue
            oid = scryfall.card_oracle_id(c)
            if oid in seen_oracle:
                continue
            seen_oracle.add(oid)
            copy.write_row(scryfall.card_row(c))
            n_cards += 1
            n_gc += bool(c.get("game_changer"))
            for row in scryfall.name_rows(c):
                if row[:2] not in seen_names:
                    seen_names.add(row[:2])
                    name_buf.append(row)
    with conn.cursor() as cur, cur.copy(_copy_sql("card_names", scryfall.NAME_COLUMNS)) as copy:
        for row in name_buf:
            copy.write_row(row)
    return {"cards": n_cards, "names": len(name_buf), "game_changers": n_gc}


def _validate_cards(conn: Connection) -> None:
    min_cards = _env_int("MIN_CARDS", 25000)
    min_gc = _env_int("MIN_GC", 30)
    max_gc = _env_int("MAX_GC", 150)
    cards = _count(conn, "card.cards_staging")
    _check(cards > min_cards, f"only {cards} cards staged, expected more than {min_cards}")
    nulls = _scalar(conn, "SELECT count(*) FROM card.cards_staging WHERE oracle_id IS NULL")
    _check(nulls == 0, f"{nulls} cards have no oracle_id")
    gc = _scalar(conn, "SELECT count(*) FROM card.cards_staging WHERE game_changer")
    _check(min_gc <= gc <= max_gc, f"{gc} Game Changers flagged, expected {min_gc} to {max_gc}")


def load_cards(conn: Connection, path: Path, bulk_updated_at: str) -> dict:
    """Load oracle_cards into card.cards and card.card_names."""
    return _load_group(
        conn, ["cards", "card_names"], lambda cn: _fill_cards(cn, path), _validate_cards, "oracle_cards", bulk_updated_at
    )


# --- printings (default_cards) --------------------------------------------------------------

def _fill_printings(conn: Connection, path: Path) -> dict:
    n = 0
    with conn.cursor() as cur, cur.copy(_copy_sql("printings", scryfall.PRINTING_COLUMNS)) as copy:
        for c in scryfall.iter_records(path):
            copy.write_row(scryfall.printing_row(c))
            n += 1
    return {"printings": n}


def _validate_printings(conn: Connection) -> None:
    printings = _count(conn, "card.printings_staging")
    cards = _count(conn, "card.cards")  # live table, loaded just before in the same run
    _check(printings > cards, f"{printings} printings staged, expected more than {cards} cards")


def load_printings(conn: Connection, path: Path, bulk_updated_at: str) -> dict:
    """Load default_cards into card.printings."""
    return _load_group(
        conn, ["printings"], lambda cn: _fill_printings(cn, path), _validate_printings, "default_cards", bulk_updated_at
    )


# --- rulings --------------------------------------------------------------------------------

def _fill_rulings(conn: Connection, path: Path) -> dict:
    n = 0
    with conn.cursor() as cur, cur.copy(_copy_sql("rulings", scryfall.RULING_COLUMNS)) as copy:
        for r in scryfall.iter_records(path):
            copy.write_row(scryfall.ruling_row(r))
            n += 1
    return {"rulings": n}


def load_rulings(conn: Connection, path: Path, bulk_updated_at: str) -> dict:
    """Load rulings into card.rulings."""
    return _load_group(
        conn, ["rulings"], lambda cn: _fill_rulings(cn, path), lambda cn: None, "rulings", bulk_updated_at
    )


# --- oracle tags ----------------------------------------------------------------------------

def _fill_tags(conn: Connection, path: Path) -> dict:
    """COPY tags, then links. One COPY at a time per connection, so link rows are buffered."""
    seen_tags: set = set()
    seen_links: set = set()
    link_buf: list = []
    n_tags = 0
    with conn.cursor() as cur, cur.copy(_copy_sql("oracle_tags", scryfall.TAG_COLUMNS)) as copy:
        for t in scryfall.iter_records(path):
            tag, links = scryfall.tag_rows(t)
            if tag is None or tag[0] in seen_tags:
                continue
            seen_tags.add(tag[0])
            copy.write_row(tag)
            n_tags += 1
            for link in links:
                if link[:2] not in seen_links:
                    seen_links.add(link[:2])
                    link_buf.append(link)
    with conn.cursor() as cur, cur.copy(_copy_sql("card_oracle_tags", scryfall.CARD_TAG_COLUMNS)) as copy:
        for link in link_buf:
            copy.write_row(link)
    return {"tags": n_tags, "card_tags": len(link_buf)}


def load_tags(conn: Connection, path: Path, bulk_updated_at: str) -> dict:
    """Load oracle_tags into card.oracle_tags and card.card_oracle_tags."""
    return _load_group(
        conn,
        ["oracle_tags", "card_oracle_tags"],
        lambda cn: _fill_tags(cn, path),
        lambda cn: None,
        "oracle_tags",
        bulk_updated_at,
    )


# --- Commander Spellbook combos -------------------------------------------------------------

def _fill_combos(conn: Connection, path: Path) -> dict:
    """COPY combos, then combo_cards. One COPY at a time per connection, so card rows are buffered."""
    seen_combos: set = set()
    card_buf: list = []
    n_combos = 0
    with conn.cursor() as cur, cur.copy(_copy_sql("combos", spellbook.COMBO_COLUMNS)) as copy:
        for v in spellbook.iter_variants(path):
            if not spellbook.is_ok(v) or v["id"] in seen_combos:
                continue
            seen_combos.add(v["id"])
            copy.write_row(spellbook.combo_row(v))
            n_combos += 1
            card_buf.extend(spellbook.combo_card_rows(v))
    with conn.cursor() as cur, cur.copy(_copy_sql("combo_cards", spellbook.COMBO_CARD_COLUMNS)) as copy:
        for row in card_buf:
            copy.write_row(row)
    return {"combos": n_combos, "combo_cards": len(card_buf)}


def _validate_combos(conn: Connection) -> None:
    min_combos = _env_int("MIN_COMBOS", 1000)
    combos = _count(conn, "card.combos_staging")
    _check(combos > min_combos, f"only {combos} combos staged, expected more than {min_combos}")


def load_combos(conn: Connection, path: Path, bulk_updated_at: str) -> dict:
    """Load Commander Spellbook variants (status OK) into card.combos and card.combo_cards."""
    return _load_group(
        conn,
        ["combos", "combo_cards"],
        lambda cn: _fill_combos(cn, path),
        _validate_combos,
        "spellbook",
        bulk_updated_at,
    )
