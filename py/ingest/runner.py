"""Ingest runs: record a run, download what changed, load and swap it, then ask analysis to rebuild tags.

Sources (the `source` argument):
  scryfall  bulk types oracle_cards, default_cards, rulings
  tags      bulk type oracle_tags
  spellbook https://json.commanderspellbook.com/variants.json
  all       all of the above

Only one run at a time. start_if_idle() checks and records a run under one lock.
"""

from __future__ import annotations

import os
import sys
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from mtg_common.db import connect
from ingest import loader, scryfall, spellbook

SPELLBOOK_URL = "https://json.commanderspellbook.com/variants.json"
SCRYFALL_TYPES = ["oracle_cards", "default_cards", "rulings"]
TAG_TYPES = ["oracle_tags"]
# Order matters: oracle_cards must load before default_cards (printings are validated against cards).
LOADERS = {
    "oracle_cards": loader.load_cards,
    "default_cards": loader.load_printings,
    "rulings": loader.load_rulings,
    "oracle_tags": loader.load_tags,
}
BUSY_WINDOW = timedelta(hours=2)

_START_LOCK = threading.Lock()


def _wanted(source: str) -> list:
    """Bulk types to handle for a source, in load order. "spellbook" stands for the Spellbook file."""
    if source == "scryfall":
        return list(SCRYFALL_TYPES)
    if source == "tags":
        return list(TAG_TYPES)
    if source == "spellbook":
        return ["spellbook"]
    if source == "all":
        return SCRYFALL_TYPES + TAG_TYPES + ["spellbook"]
    raise ValueError(f"unknown source {source!r}")


def latest_run(conn: Connection):
    """The most recent ingest.ingest_runs row as a dict, or None."""
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM ingest.ingest_runs ORDER BY id DESC LIMIT 1")
        return cur.fetchone()


def get_run(conn: Connection, run_id: int):
    with conn.cursor(row_factory=dict_row) as cur:
        cur.execute("SELECT * FROM ingest.ingest_runs WHERE id = %s", (run_id,))
        return cur.fetchone()


def is_busy(conn: Connection) -> bool:
    """True when the latest run is still running and started less than BUSY_WINDOW ago."""
    row = latest_run(conn)
    if row is None or row["status"] != "running":
        return False
    return datetime.now(timezone.utc) - row["started_at"] < BUSY_WINDOW


def start_run(conn: Connection, source: str, trigger: str) -> int:
    row = conn.execute(
        "INSERT INTO ingest.ingest_runs (source, trigger, status) VALUES (%s, %s, 'running') RETURNING id",
        (source, trigger),
    ).fetchone()
    conn.commit()
    return row[0]


def start_if_idle(source: str, trigger: str, conn: Connection):
    """Record a new running run, unless one is already running. Returns the run id, or None when busy."""
    with _START_LOCK:
        if is_busy(conn):
            return None
        return start_run(conn, source, trigger)


def _finish_run(conn: Connection, run_id: int, status: str, counts: dict, error) -> None:
    conn.execute(
        "UPDATE ingest.ingest_runs SET status = %s, counts = %s, error = %s, finished_at = now() WHERE id = %s",
        (status, Jsonb(counts), error, run_id),
    )
    conn.commit()


def _loaded_version(conn: Connection, source: str):
    row = conn.execute("SELECT bulk_updated_at FROM card.data_versions WHERE source = %s", (source,)).fetchone()
    return row[0] if row else None


def _load_scryfall_types(conn: Connection, types: list, force: bool) -> tuple:
    """Download and load the Scryfall bulk files in `types`. Makes exactly one call to /bulk-data."""
    listing = scryfall.api_get("/bulk-data")
    available = {b["type"]: b for b in listing["data"]}
    print(f"Scryfall lists {len(available)} bulk files: {', '.join(sorted(available))}")
    bulk_dir = Path(os.environ.get("BULK_DIR", "/data/bulk"))
    bulk_dir.mkdir(parents=True, exist_ok=True)
    counts: dict = {}
    changed = False
    for t in types:
        b = available.get(t)
        if not b:
            print(f"- {t}: not offered by Scryfall, skipped")
            continue
        if not force and _loaded_version(conn, t) == b["updated_at"]:
            print(f"- {t}: already at {b['updated_at']}, skipped")
            continue
        url = b.get("jsonl_download_uri") or b["download_uri"]
        dest = bulk_dir / (t + (".jsonl" if ".jsonl" in url else ".json"))
        size = scryfall.download(url, dest)
        print(f"- {t}: downloaded {size / 1e6:.1f} MB from {url.split('/')[2]}")
        counts.update(LOADERS[t](conn, dest, b["updated_at"]))
        changed = True
        print(f"  loaded {t} (Scryfall updated_at {b['updated_at']})")
    return counts, changed


def _load_spellbook(conn: Connection, force: bool) -> tuple:
    bulk_dir = Path(os.environ.get("BULK_DIR", "/data/bulk"))
    bulk_dir.mkdir(parents=True, exist_ok=True)
    dest = bulk_dir / "spellbook.json"
    size = scryfall.download(SPELLBOOK_URL, dest, accept="application/json")
    print(f"- spellbook: downloaded {size / 1e6:.1f} MB")
    stamp = spellbook.read_timestamp(dest)
    if not force and stamp is not None and _loaded_version(conn, "spellbook") == stamp:
        print(f"- spellbook: already at {stamp}, skipped")
        return {}, False
    counts = loader.load_combos(conn, dest, stamp)
    print(f"  loaded spellbook (timestamp {stamp})")
    return counts, True


def _do_load(conn: Connection, source: str, force: bool) -> tuple:
    types = _wanted(source)
    scry_types = [t for t in types if t != "spellbook"]
    counts: dict = {}
    changed = False
    if scry_types:
        c, ch = _load_scryfall_types(conn, scry_types, force)
        counts.update(c)
        changed = changed or ch
    if "spellbook" in types:
        c, ch = _load_spellbook(conn, force)
        counts.update(c)
        changed = changed or ch
    return counts, changed


def _notify_analysis() -> None:
    """Ask analysis to rebuild its tag data. A failure is logged and ignored."""
    base = os.environ.get("ANALYSIS_URL")
    if not base:
        print("ANALYSIS_URL is not set; tag rebuild not requested")
        return
    try:
        httpx.post(base.rstrip("/") + "/tags/rebuild", timeout=120).raise_for_status()
        print("analysis tag rebuild requested")
    except Exception as e:  # noqa: BLE001 - the load itself succeeded; a rebuild can be retried later
        print(f"analysis tag rebuild failed (ignored): {e}", file=sys.stderr)


def run(
    source: str = "all",
    force: bool = False,
    trigger: str = "manual",
    conn: Connection | None = None,
    run_id: int | None = None,
):
    """Run one ingest. Returns the run id, or None when another run is already going.

    The run row is `success`, `skipped` (nothing changed) or `failed` (with the error text).
    Pass `run_id` when the row was already created with start_if_idle().
    """
    _wanted(source)  # reject unknown sources before anything is recorded
    own = conn is None
    if own:
        conn = connect()
    try:
        if run_id is None:
            run_id = start_if_idle(source, trigger, conn)
            if run_id is None:
                print("another ingest run is in progress; not started")
                return None
        try:
            counts, changed = _do_load(conn, source, force)
        except Exception as e:  # noqa: BLE001 - recorded on the run row, then reported in the log
            conn.rollback()
            msg = f"{type(e).__name__}: {e}"
            print(f"run {run_id} failed: {msg}", file=sys.stderr)
            _finish_run(conn, run_id, "failed", {}, msg)
            return run_id
        status = "success" if changed else "skipped"
        _finish_run(conn, run_id, status, counts, None)
        print(f"run {run_id} {status}: {counts}")
        if changed:
            _notify_analysis()
        return run_id
    finally:
        if own:
            conn.close()
