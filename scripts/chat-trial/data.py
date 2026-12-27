"""Everything the trial reads: one saved deck, its analysis, and card data.

The database session is forced to read-only, so a write fails at the server. It does not go through the hub,
because the hub's own reads can save an opened date, store an analysis or queue a paid AI summary.
"""

from __future__ import annotations

import difflib
import json
import os
import sys
import threading
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "libs" / "python-common"), str(ROOT / "services" / "deck-analysis-service")]

from analysis import rules as rules_module  # noqa: E402
from analysis import service, what_if  # noqa: E402
from mtg_common.analysis_models import AnalyseRequest, AnalysisSettings, DeckAnalysis, Intent, WhatIfRequest  # noqa: E402

CARD_SQL = """
SELECT oracle_id, name, mana_cost, cmc, type_line, oracle_text, color_identity, legal_commander, game_changer,
       raw->'prices'->>'usd', edhrec_rank FROM card.cards WHERE oracle_id = ANY(%s)
"""


def read_env() -> dict[str, str]:
    """.env as a dict. Values are used, never printed."""
    out = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            out[key.strip()] = value.strip().strip("'\"")
    return out


def connect(user: str, password: str) -> psycopg.Connection:
    return psycopg.connect(host="127.0.0.1", port=5432, dbname="mtg", user=user, password=password, autocommit=True,
                           connect_timeout=5, options="-c default_transaction_read_only=on")


class CardIndex:
    """Turns a card name into an id, or into close names when it is wrong. Knows both sides of two-faced cards."""

    def __init__(self, rows: list[tuple[str, str]]):
        self.names = {i: name for i, name in rows}
        self._ids: dict[str, str] = {}
        for i, name in rows:
            self._ids.setdefault(name.lower(), i)
        for i, name in rows:
            for face in name.split(" // "):
                self._ids.setdefault(face.lower(), i)

    def find(self, name: str) -> str | None:
        return self._ids.get(name.strip().replace("\u2019", "'").lower())

    def close(self, name: str) -> list[str]:
        hits = difflib.get_close_matches(name.strip().lower(), self._ids, n=3, cutoff=0.7)
        return list(dict.fromkeys(self.names[self._ids[h]] for h in hits))


class Deck:
    """One saved deck with its analysis, worked out in memory with the app's own code."""

    def __init__(self, name: str, analysis: DeckAnalysis, index: CardIndex, conn=None, intent=None, settings=None,
                 rules=None, weights=None):
        self.name, self.analysis, self.index = name, analysis, index
        self._conn, self._lock = conn, threading.Lock()
        self._intent, self._settings, self._rules, self._weights = intent, settings, rules, weights
        self.in_deck = {c.oracle_id: c for c in analysis.cards if c.board.value != "maybe"}
        self.colours = set(analysis.stats.color_identity)

    def card_details(self, ids: list[str]) -> dict[str, dict]:
        with self._lock:
            rows = self._conn.execute(CARD_SQL, (ids,)).fetchall()
            rulings: dict[str, list[str]] = {}
            for oid, comment in self._conn.execute(
                    "SELECT oracle_id, comment FROM card.rulings WHERE oracle_id = ANY(%s) ORDER BY published_at DESC",
                    (ids,)):
                rulings.setdefault(oid, []).append(comment)
        return {r[0]: {"name": r[1], "mana_cost": r[2], "mana_value": r[3], "type": r[4], "text": r[5],
                       "colour_identity": r[6], "legal_in_commander": r[7], "game_changer": r[8],
                       "approx_price_usd": r[9], "popularity_rank": r[10], "rulings": rulings.get(r[0], [])[:4]} for r in rows}

    def compare(self, add: list[str], cut: list[str]):
        request = WhatIfRequest(add=add, cut=cut, intent=self._intent, settings=self._settings)
        with self._lock:
            return what_if.compare(self._conn, self.analysis, request, self._rules, self._weights)


def list_decks(env: dict[str, str]) -> list[tuple]:
    """(id, name, current version, intent dict) of every saved deck."""
    with connect("api_rw", env["API_DB_PASSWORD"]) as conn:
        return conn.execute("""
            SELECT d.id, d.name, d.current_version_id, json_build_object('target_bracket', i.target_bracket,
                   'win_turn', i.win_turn, 'is_cedh', i.is_cedh, 'combo_timing', i.combo_timing)
            FROM app.decks d LEFT JOIN app.deck_intent i ON i.deck_id = d.id
            WHERE d.current_version_id IS NOT NULL ORDER BY d.id""").fetchall()


def load_deck(env: dict[str, str], deck_id: int) -> Deck:
    row = next((d for d in list_decks(env) if d[0] == deck_id), None)
    if row is None:
        raise SystemExit(f"No saved deck has number {deck_id}.")
    _, name, version, intent = row
    with connect("api_rw", env["API_DB_PASSWORD"]) as app:
        cards = app.execute("SELECT oracle_id, qty, board FROM app.deck_cards WHERE version_id = %s", (version,)).fetchall()
        threshold = app.execute("SELECT value FROM app.settings WHERE key = 'extra_turn_threshold'").fetchone()
    settings = AnalysisSettings(extra_turn_threshold=int(threshold[0]) if threshold else 2)
    intent = Intent.model_validate(intent)
    rules, weights = rules_module.load(), rules_module.load_power_weights()
    conn = connect("analysis_rw", env["ANALYSIS_DB_PASSWORD"])
    request = AnalyseRequest(deck_version_id=version, intent=intent, settings=settings,
                             cards=[{"oracle_id": o, "qty": q, "board": b} for o, q, b in cards])
    analysis, _ = service.compute(conn, request, rules, weights)
    index = CardIndex(conn.execute("SELECT oracle_id, name FROM card.cards ORDER BY legal_commander DESC, name").fetchall())
    return Deck(name, analysis, index, conn, intent, settings, rules, weights)


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
