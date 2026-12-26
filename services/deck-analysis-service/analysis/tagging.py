"""Baseline mechanic tagging: regex and Oracle Tag matches against config/rules/keywords.yaml.

No keyword ids are hard-coded here. Everything comes from the Rules object (see analysis/rules.py).
Output goes to analysis.card_mechanics; read it back with tags_for().
"""

from __future__ import annotations

import re
import time

from psycopg.types.json import Jsonb

from analysis import rules as rules_module
from analysis.rules import Rules
from analysis.types import ENABLER, ORACLE_TAG, PAYOFF, CardTag

REGEX = "regex"
TYPE = "type"  # matched by a word in the type line (rules `types`)

_CARDS_SQL = """
SELECT c.oracle_id, c.name, c.type_line, c.oracle_text,
       COALESCE(array_agg(t.slug) FILTER (WHERE t.slug IS NOT NULL), '{}') AS oracle_tags
FROM card.cards c
LEFT JOIN card.card_oracle_tags co ON co.oracle_id = c.oracle_id
LEFT JOIN card.oracle_tags t ON t.id = co.tag_id
GROUP BY c.oracle_id, c.name, c.type_line, c.oracle_text
"""


def prepare_text(oracle_text: str | None, name: str) -> str:
    """Lower-case the oracle text and replace the card's name and face names with "~".

    The full name is replaced first (it is the longest), then each face name, longest first.
    Matches only whole names, so "Fire" inside "Fireball" is left alone.
    """
    text = (oracle_text or "").lower()
    names = {name.lower()} | {part.lower() for part in name.split(" // ")}
    for n in sorted((x for x in names if x), key=len, reverse=True):
        text = re.sub(r"(?<!\w)" + re.escape(n) + r"(?!\w)", "~", text)
    return text


# "Its controller creates ..." and the like, just before a match: somebody else gets what is made. "Each player" and
# "target player" are not here, since you are or can be one of them.
_SOMEONE_ELSE = re.compile(r"\b(?:controllers?|opponents?|owners?|that player|defending player)(?: may)? $")


def _any_match(patterns, text: str, own_only: bool = False) -> bool:
    """own_only: leave out matches whose subject is another player."""
    return any(not (own_only and _SOMEONE_ELSE.search(text, max(0, m.start() - 40), m.start()))
               for p in patterns for m in p.finditer(text))


def tag_card(name: str, type_line: str | None, oracle_text: str | None,
             oracle_tag_slugs: set[str], rules: Rules) -> list[CardTag]:
    """All baseline tags for one card.

    Order: rules keyword order; within a keyword, enabler before payoff; within a role, regex before
    oracle_tag. Each (keyword, role, source) appears at most once because each branch adds one tag.
    """
    text = prepare_text(oracle_text, name)
    type_words = set((type_line or "").split())
    front_words = set((type_line or "").split(" // ")[0].split())
    tags: list[CardTag] = []
    for k in rules.keywords:
        # exclude_types only guards the text and type rules: an Oracle Tag is a person's judgement
        # on the card, so it always counts.
        excluded = bool(type_words & set(k.exclude_types))
        oracle_hit = any(slug in oracle_tag_slugs for slug in k.oracle_tags)
        if not excluded and _any_match(k.enabler_patterns, text, k.own_only):
            tags.append(CardTag(k.id, ENABLER, REGEX))
        if oracle_hit and k.oracle_tag_role == ENABLER:
            tags.append(CardTag(k.id, ENABLER, ORACLE_TAG))
        if not excluded and _any_match(k.payoff_patterns, text):
            tags.append(CardTag(k.id, PAYOFF, REGEX))
        if (oracle_hit and k.oracle_tag_role == PAYOFF) or any(s in oracle_tag_slugs for s in k.payoff_oracle_tags):
            tags.append(CardTag(k.id, PAYOFF, ORACLE_TAG))
        if not excluded and k.types and front_words & set(k.types):
            tags.append(CardTag(k.id, k.types_role, TYPE))
    return tags


def signals_for(oracle_text: str | None, name: str, oracle_tag_slugs: set[str], rules: Rules) -> set[str]:
    """Ids of the bracket signals (rules.signals) this card matches."""
    text = prepare_text(oracle_text, name)
    found: set[str] = set()
    for s in rules.signals:
        if _any_match(s.patterns, text) or set(s.oracle_tags) & oracle_tag_slugs:
            found.add(s.id)
    return found


def rebuild(conn, rules: Rules) -> dict:
    """Re-tag every card and replace analysis.card_mechanics in one transaction.

    Pass a connection in autocommit mode (or commit yourself): the work runs in conn.transaction().
    Returns {"rules_version", "cards_tagged", "tags_written", "seconds"}.
    """
    started = time.monotonic()
    rows: list[tuple] = []
    cards_tagged = 0
    with conn.transaction():
        cards = conn.execute(_CARDS_SQL).fetchall()
        for oracle_id, name, type_line, oracle_text, slugs in cards:
            tags = tag_card(name, type_line, oracle_text, set(slugs), rules)
            if tags:
                cards_tagged += 1
            for t in tags:
                rows.append((oracle_id, t.keyword, t.role, t.source, rules.version))
        conn.execute("DELETE FROM analysis.card_mechanics")
        with conn.cursor().copy(
            "COPY analysis.card_mechanics (oracle_id, keyword, role, source, rules_version) FROM STDIN"
        ) as copy:
            for row in rows:
                copy.write_row(row)
        conn.execute(
            "INSERT INTO analysis.mechanic_rules (rules_version, body) VALUES (%s, %s) "
            "ON CONFLICT (rules_version) DO UPDATE SET body = EXCLUDED.body",
            (rules.version, Jsonb(rules.body)),
        )
    return {
        "rules_version": rules.version,
        "cards_tagged": cards_tagged,
        "tags_written": len(rows),
        "seconds": round(time.monotonic() - started, 3),
    }


def current_rules_version(conn) -> str | None:
    """The rules_version stored on card_mechanics rows (any row), or None if nothing is tagged."""
    row = conn.execute("SELECT rules_version FROM analysis.card_mechanics LIMIT 1").fetchone()
    return row[0] if row else None


def tags_for(conn, oracle_ids: list[str], rules: Rules | None = None) -> dict[str, list[CardTag]]:
    """Stored tags for the given cards, one per (keyword, role).

    When several rows exist for the same keyword and role, the oracle_tag one is kept, because the AI
    may not remove it.
    Lists are sorted by rules keyword order, enabler before payoff. Every requested id is a key.
    rules is optional; when omitted the default rules file is loaded to get the keyword order.
    """
    result: dict[str, list[CardTag]] = {oid: [] for oid in oracle_ids}
    if not oracle_ids:
        return result
    if rules is None:
        rules = rules_module.load()
    order = {k.id: i for i, k in enumerate(rules.keywords)}

    rows = conn.execute(
        "SELECT oracle_id, keyword, role, source FROM analysis.card_mechanics "
        "WHERE oracle_id = ANY(%s)",
        (list(oracle_ids),),
    ).fetchall()
    chosen: dict[tuple[str, str, str], str] = {}
    for oracle_id, keyword, role, source in rows:
        key = (oracle_id, keyword, role)
        if key not in chosen or source == ORACLE_TAG:
            chosen[key] = source

    for (oracle_id, keyword, role), source in chosen.items():
        result.setdefault(oracle_id, []).append(CardTag(keyword, role, source))
    for tags in result.values():
        tags.sort(key=lambda t: (order.get(t.keyword, len(order)), 0 if t.role == ENABLER else 1))
    return result
