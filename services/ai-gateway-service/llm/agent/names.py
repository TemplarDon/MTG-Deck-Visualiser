"""Card names to oracle_ids, and close names for a wrong one."""

from __future__ import annotations

import difflib
import threading
import unicodedata
from collections.abc import Callable

import psycopg


def plain(name: str) -> str:
    """Lower case, straight apostrophes, single spaces and no accents, so "Lorien" finds "Lórien"."""
    folded = unicodedata.normalize("NFKD", name.replace("\u2019", "'"))
    return " ".join("".join(c for c in folded if not unicodedata.combining(c)).lower().split())


class CardIndex:
    """Knows both sides of two-faced cards. A full name wins over a face, and earlier rows win over later ones."""

    def __init__(self, rows: list[tuple[str, str]]):
        self.names = dict(rows)                 # oracle_id -> name
        self._ids: dict[str, str] = {}
        for oracle_id, name in rows:
            self._ids.setdefault(plain(name), oracle_id)
        for oracle_id, name in rows:
            for face in name.split(" // "):
                self._ids.setdefault(plain(face), oracle_id)

    def find(self, name: str) -> str | None:
        return self._ids.get(plain(name))

    def close(self, name: str) -> list[str]:
        hits = difflib.get_close_matches(plain(name), self._ids, n=3, cutoff=0.7)
        return list(dict.fromkeys(self.names[self._ids[h]] for h in hits))


class NameCache:
    """The index of every card, read once and again when the card data changes."""

    def __init__(self, conn_factory: Callable[[], psycopg.Connection]):
        self._conn_factory = conn_factory
        self._lock = threading.Lock()
        self._version: object = None
        self._index: CardIndex | None = None

    def get(self) -> CardIndex:
        with self._lock, self._conn_factory() as conn:
            version = conn.execute("SELECT max(loaded_at), count(*) FROM card.data_versions").fetchone()
            if self._index is None or version != self._version:
                self._index = CardIndex(conn.execute(
                    "SELECT oracle_id, name FROM card.cards ORDER BY legal_commander DESC, name, oracle_id").fetchall())
                self._version = version
            return self._index
