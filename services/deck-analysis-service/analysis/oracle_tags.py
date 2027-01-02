"""Scryfall oracle tags: by words, for the oracle_tags filter of a card search, and weighed, for cards like a card.

There are thousands of tags and the chat AI can't know their slugs, so it looks them up by what they are about. The list
is read once and again when the card data changes.
"""

from __future__ import annotations

import difflib
import math
import re
import threading
from dataclasses import dataclass
from functools import lru_cache

from mtg_common.analysis_models import OracleTag

from analysis import rules, service

DEFAULT_LIMIT = 10
CLOSE_FOR_UNKNOWN = 5
_SMALL = {"a", "an", "and", "are", "at", "by", "card", "cards", "do", "does", "for", "from", "help", "in", "into", "is",
          "it", "me", "my", "of", "on", "or", "that", "the", "their", "them", "to", "way", "ways", "what", "which",
          "with", "works", "you", "your"}


_SQL = """
SELECT t.slug, max(t.label), max(t.description), count(co.oracle_id)
FROM card.oracle_tags t JOIN card.card_oracle_tags co ON co.tag_id = t.id
WHERE t.slug IS NOT NULL
GROUP BY t.slug
"""
_TAGGED_SQL = "SELECT count(DISTINCT oracle_id) FROM card.card_oracle_tags"
_CARD_SQL = """
SELECT c.name, COALESCE(array_agg(t.slug) FILTER (WHERE t.slug IS NOT NULL), '{}')
FROM card.cards c
LEFT JOIN card.card_oracle_tags co ON co.oracle_id = c.oracle_id
LEFT JOIN card.oracle_tags t ON t.id = co.tag_id
WHERE c.oracle_id = %s
GROUP BY c.name
"""


@dataclass(frozen=True)
class _Tag:
    slug: str
    label: str
    description: str
    cards: int
    name: frozenset[str]          # the words of the slug and label
    described: frozenset[str]     # the words of the description

    def out(self) -> OracleTag:
        return OracleTag(slug=self.slug, label=self.label or None, description=self.description or None, cards=self.cards)


@dataclass(frozen=True)
class _Cached:
    version: str
    tags: dict[str, _Tag]
    weights: dict[str, float]


_cache: _Cached | None = None
_lock = threading.Lock()


def _read(conn) -> _Cached:
    global _cache
    version = service.data_version(conn)
    with _lock:
        if _cache is None or _cache.version != version:
            found = {}
            for slug, label, description, cards in conn.execute(_SQL).fetchall():
                label, description = label or "", description or ""
                found[slug] = _Tag(slug, label, description, cards, frozenset(_split(f"{slug.replace('-', ' ')} {label}")),
                                   frozenset(_split(description)))
            tagged = conn.execute(_TAGGED_SQL).fetchone()[0]
            weights = {t.slug: math.log(tagged / t.cards) for t in found.values() if not skipped(t.slug)}
            _cache = _Cached(version, found, weights)
        return _cache


@lru_cache(maxsize=None)
def _skip_rules() -> tuple[re.Pattern | None, frozenset[str], frozenset[str]]:
    config = rules.load_oracle_tag_rules()
    patterns = config.get("skip_patterns") or []
    return (re.compile("|".join(f"(?:{p})" for p in patterns)) if patterns else None,
            frozenset(config.get("skip") or []), frozenset(config.get("keep") or []))


def skipped(slug: str) -> bool:
    """The tag is about a card's printing, name or history, not what it does (config/rules/oracle-tags.yaml). The
    lookup leaves it out and it weighs nothing; a search by oracle_tags still takes it."""
    pattern, skip, keep = _skip_rules()
    return slug not in keep and (slug in skip or bool(pattern and pattern.search(slug)))


def tags(conn) -> dict[str, _Tag]:
    """slug -> tag, for every tag some card has."""
    return _read(conn).tags


def weights(conn) -> dict[str, float]:
    """slug -> how much sharing the tag says two cards are alike: ln(cards with any tag / cards with this one), so a
    tag on few cards counts more. Skipped tags are left out: sharing them says nothing."""
    return _read(conn).weights


def of_card(conn, oracle_id: str) -> tuple[str, set[str]] | None:
    """The card's name and tag slugs, or None when no card has the id."""
    row = conn.execute(_CARD_SQL, (oracle_id,)).fetchone()
    return None if row is None else (row[0], set(row[1]))


def _stem(word: str) -> str:
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def _split(text: str) -> list[str]:
    return [_stem(w) for w in re.findall(r"[a-z0-9/+]+", text.lower())]


def _words(text: str) -> list[str]:
    return list(dict.fromkeys(w for w in _split(text) if w not in _SMALL))


def _has(words: frozenset[str], word: str) -> bool:
    """A word of the tag starts with it, so "ramp" finds "ramp" and "ramping" but not "trample"."""
    return word in words or any(w.startswith(word) for w in words)


def find(conn, text: str, limit: int = DEFAULT_LIMIT) -> list[OracleTag]:
    """The tags that best match the words: most words in the slug, label or description first, then most whole words
    in the slug or label, then most that begin a word there, then the shorter name, then the most cards. A tag must hold at least one of the words."""
    words = _words(text)
    if not words:
        return []
    ranked = []
    for tag in tags(conn).values():
        if skipped(tag.slug):
            continue
        whole = sum(w in tag.name for w in words)
        in_name = sum(_has(tag.name, w) for w in words)
        in_text = sum(_has(tag.name, w) or _has(tag.described, w) for w in words)
        if in_text:
            ranked.append(((-in_text, -whole, -in_name, len(tag.name), -tag.cards, tag.slug), tag))
    ranked.sort(key=lambda r: r[0])
    return [tag.out() for _, tag in ranked[:limit]]


def unknown(conn, slugs: list[str]) -> str | None:
    """A plain sentence naming the slugs that are not tags, with close ones. None when all are tags."""
    known = tags(conn)
    missing = [s for s in dict.fromkeys(slugs) if s not in known]
    if not missing:
        return None
    close: list[str] = []
    for slug in missing:
        close += difflib.get_close_matches(slug, known, n=3, cutoff=0.75)
        close += [t.slug for t in find(conn, slug.replace("-", " "), CLOSE_FOR_UNKNOWN)]
    close = [s for s in dict.fromkeys(close) if s not in slugs][:CLOSE_FOR_UNKNOWN]
    named = ", ".join(missing)
    return f"No oracle tag is called {named}." + (f" Close tags: {', '.join(close)}." if close else "")
