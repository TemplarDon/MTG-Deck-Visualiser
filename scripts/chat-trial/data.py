"""Everything the trial reads: one saved deck, its analysis, and card data.

The database sessions are forced to read-only, so a write fails at the server. It does not go through the hub,
because the hub's own reads can save an opened date, store an analysis or queue a paid AI summary.
"""

from __future__ import annotations

import json
import os
import sys
import threading
from collections.abc import Callable
from pathlib import Path

import psycopg

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "libs" / "python-common"), str(ROOT / "services" / "deck-analysis-service"),
                str(ROOT / "services" / "ai-gateway-service")]

from analysis import rules as rules_module  # noqa: E402
from analysis import service  # noqa: E402
from llm.agent.names import CardIndex, NameCache  # noqa: E402
from mtg_common.analysis_models import AnalyseRequest, AnalysisSettings, DeckAnalysis, Intent  # noqa: E402


def read_env() -> dict[str, str]:
    """.env as a dict. Values are used, never printed."""
    out = {}
    for line in (ROOT / ".env").read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and not key.lstrip().startswith("#"):
            out[key.strip()] = value.strip().strip("'\"")
    return out


def connect(user: str, password: str, autocommit: bool = True) -> psycopg.Connection:
    """TRIAL_DB_HOST=db when the trial runs in a container on the Compose network."""
    return psycopg.connect(host=os.environ.get("TRIAL_DB_HOST", "127.0.0.1"), port=5432, dbname="mtg", user=user, password=password, autocommit=autocommit,
                           connect_timeout=5, options="-c default_transaction_read_only=on")


class Deck:
    """One saved deck with its analysis, worked out in memory with the app's own code.

    conn is shared by the analysis calls, one at a time (lock). conn_factory makes a new connection for each read of the
    chat's own card code, as in the gateway.
    """

    def __init__(self, name: str, analysis: DeckAnalysis, conn, conn_factory: Callable[[], psycopg.Connection],
                 intent: Intent, settings: AnalysisSettings, rules, weights):
        self.name, self.analysis, self.conn, self.conn_factory = name, analysis, conn, conn_factory
        self.intent, self.settings, self.rules, self.weights = intent, settings, rules, weights
        self.lock = threading.Lock()
        self.in_deck = {c.oracle_id: c for c in analysis.cards if c.board.value != "maybe"}
        self.index: CardIndex = NameCache(conn_factory).get()

    def synergy_average(self) -> int:
        """The Deck page's synergy figure, as the chat's brief gives it."""
        spells = [c for c in self.in_deck.values() if c.group.value != "Land"]
        count = sum(c.qty for c in spells)
        return round(sum(c.score * c.qty for c in spells) / count) if count else 0


def analysed(name: str, request: AnalyseRequest, conn, conn_factory) -> Deck:
    """Analyses the cards in memory. Nothing is stored."""
    rules, weights = rules_module.load(), rules_module.load_power_weights()
    analysis, _ = service.compute(conn, request, rules, weights)
    return Deck(name, analysis, conn, conn_factory, request.intent, request.settings, rules, weights)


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
    request = AnalyseRequest(deck_version_id=version, intent=Intent.model_validate(intent), settings=settings,
                             cards=[{"oracle_id": o, "qty": q, "board": b} for o, q, b in cards])
    password = env["ANALYSIS_DB_PASSWORD"]
    return analysed(name, request, connect("analysis_rw", password), lambda: connect("analysis_rw", password, autocommit=False))


def as_json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))
