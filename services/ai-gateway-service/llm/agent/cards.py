"""Card data from the card tables. Every read is in a read-only transaction with a time limit."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import contextmanager

import psycopg

_CARDS = """
SELECT oracle_id, name, mana_cost, cmc, type_line, coalesce(oracle_text, ''), color_identity, legal_commander,
       game_changer, (raw->'prices'->>'usd')::float, edhrec_rank
FROM card.cards WHERE oracle_id = ANY(%s)
"""
_RULINGS = "SELECT oracle_id, comment FROM card.rulings WHERE oracle_id = ANY(%s) ORDER BY published_at DESC, comment"

# Combos that use every named card. `missing` counts the pieces the deck lacks; one that needs an illegal or
# off-colour card, or another commander, is counted but not returned.
_COMBOS = """
WITH named AS (
  SELECT combo_id FROM card.combo_cards WHERE oracle_id = ANY(%(named)s)
  GROUP BY combo_id HAVING count(DISTINCT oracle_id) = %(count)s
), found AS (
  SELECT cc.combo_id, array_agg(cc.oracle_id ORDER BY k.name) AS cards,
         count(*) FILTER (WHERE NOT cc.oracle_id = ANY(%(deck)s)) AS missing,
         bool_and(coalesce(k.legal_commander AND (%(colours)s::text[] IS NULL OR k.color_identity <@ %(colours)s::text[]), false)
                  AND (NOT cc.must_be_commander OR cc.oracle_id = ANY(%(commanders)s))) AS playable
  FROM card.combo_cards cc JOIN named USING (combo_id) LEFT JOIN card.cards k USING (oracle_id)
  GROUP BY cc.combo_id
)
SELECT f.cards, f.missing, c.card_count, c.produces, c.mana_needed, c.description,
       count(*) OVER () AS playable, (SELECT count(*) FROM found WHERE NOT playable) AS not_playable
FROM found f JOIN card.combos c ON c.id = f.combo_id
WHERE f.playable ORDER BY f.missing, c.popularity DESC NULLS LAST, c.id LIMIT %(limit)s
"""
_NOT_PLAYABLE = _COMBOS.split("SELECT f.cards")[0] + "SELECT count(*) FROM found WHERE NOT playable"


class CardData:
    def __init__(self, conn_factory: Callable[[], psycopg.Connection]):
        self._conn_factory = conn_factory

    @contextmanager
    def _read(self):
        with self._conn_factory() as conn:
            conn.execute("SET TRANSACTION READ ONLY")
            conn.execute("SET LOCAL statement_timeout = '8s'")
            yield conn

    def details(self, ids: Iterable[str], rulings: int = 0) -> dict[str, dict]:
        """oracle_id -> what the AI may know about the card, in the order asked."""
        ids = list(dict.fromkeys(ids))
        with self._read() as conn:
            rows = {r[0]: r for r in conn.execute(_CARDS, (ids,)).fetchall()}
            notes: dict[str, list[str]] = {}
            if rulings:
                for oracle_id, comment in conn.execute(_RULINGS, (ids,)):
                    notes.setdefault(oracle_id, []).append(comment)
        out = {}
        for i in ids:
            if (r := rows.get(i)) is None:
                continue
            out[i] = {"name": r[1], "mana_cost": r[2], "mana_value": r[3], "type": r[4], "text": r[5],
                      "colour_identity": r[6], "legal_in_commander": r[7], "game_changer": r[8],
                      "approx_price_usd": r[9], "popularity_rank": r[10]}
            if rulings:
                out[i]["rulings"] = notes.get(i, [])[:rulings]
        return out

    def pictures(self, ids: Iterable[str]) -> dict[str, dict]:
        """oracle_id -> picture addresses, for the page. The AI never gets them."""
        with self._read() as conn:
            return dict(conn.execute("SELECT oracle_id, image_uris FROM card.cards WHERE oracle_id = ANY(%s) "
                                     "AND image_uris IS NOT NULL", (list(ids),)).fetchall())

    def combos(self, named: list[str], deck: list[str], commanders: list[str], colours: list[str] | None,
               limit: int) -> tuple[list[dict], int, int]:
        """(combos with the fewest missing pieces first, how many the deck may play, how many it may not)."""
        named = list(dict.fromkeys(named))
        values = {"named": named, "count": len(named), "deck": deck, "commanders": commanders, "colours": colours,
                  "limit": limit}
        with self._read() as conn:
            rows = conn.execute(_COMBOS, values).fetchall()
            blocked = rows[0][7] if rows else conn.execute(_NOT_PLAYABLE, values).fetchone()[0]
        return ([{"cards": r[0], "missing": r[1], "card_count": r[2], "produces": r[3], "mana_needed": r[4],
                  "description": r[5] or ""} for r in rows], rows[0][6] if rows else 0, blocked)
