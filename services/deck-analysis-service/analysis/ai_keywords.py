"""AI-made keywords: keywords the AI proposed for a deck's theme, read from llm.ai_keywords (enabled rows only).

Like typal.py, each keyword is made per deck on top of the curated rules. A card gets the keyword's tag when
its Oracle ID is listed for that role, its lower-cased oracle text matches one of that role's patterns, or it
carries one of that role's Scryfall Oracle Tags (the card's tags come from load_deck_cards, as for curated rules).
A card also holds the role when the card pass answer added this keyword id with that role (card.ai_adds).
A keyword counts only when one deck card pays it off and a different deck card enables it (in-deck cards only).
Nothing here calls the AI: this module only reads the table, which the llm service writes.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import re
from dataclasses import dataclass, field

import psycopg

from analysis.rules import DEFAULT_RELATION_WEIGHT, KeywordRule, Rules
from analysis.types import ENABLER, PAYOFF, CardTag, DeckCard

log = logging.getLogger("analysis.ai_keywords")

AI = "ai"
GROUP = "AI-made"
COLOR = "#7fb8a4"
ROLES = (ENABLER, PAYOFF)

_SQL = """
SELECT id, name, definition, enabler_description, payoff_description,
       enabler_patterns, payoff_patterns, cards, relations,
       enabler_oracle_tags, payoff_oracle_tags
FROM llm.ai_keywords
WHERE enabled
ORDER BY id
"""


@dataclass(frozen=True)
class AIKeyword:
    id: str
    name: str
    definition: str
    enabler_description: str
    payoff_description: str
    enabler_patterns: list[str] = field(default_factory=list)
    payoff_patterns: list[str] = field(default_factory=list)
    cards: list[dict] = field(default_factory=list)       # [{oracle_id, role}]
    relations: list[dict] = field(default_factory=list)   # [{keyword, weight}]
    enabler_oracle_tags: list[str] = field(default_factory=list)  # Scryfall Oracle Tag slugs
    payoff_oracle_tags: list[str] = field(default_factory=list)


def load(conn) -> list[AIKeyword]:
    """The enabled AI keywords, ordered by id. Any database error (for example the llm schema missing)
    is logged and gives [], so analysis never fails because of the AI."""
    try:
        # The savepoint keeps a failed query from aborting the caller's transaction.
        with conn.transaction():
            rows = conn.execute(_SQL).fetchall()
    except psycopg.Error as exc:
        log.warning("AI keywords unavailable, analysing with curated keywords only: %s", exc)
        return []
    return [AIKeyword(*row) for row in rows]


def digest(rows: list[AIKeyword]) -> str:
    """A stable digest of the loaded rows. Changes when one is added, edited or switched off.
    The digest of no rows is the value an analysis stored before AI keywords carries."""
    body = json.dumps([dataclasses.asdict(r) for r in rows], sort_keys=True, default=str)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


def _compile(patterns: list[str]) -> list[re.Pattern]:
    out = []
    for pattern in patterns:
        try:
            out.append(re.compile(pattern))
        except (re.error, TypeError) as exc:
            log.warning("skipping AI keyword pattern %r: %s", pattern, exc)
    return out


def _roles_of(cards: list[DeckCard], row: AIKeyword) -> dict[str, set[str]]:
    """oracle_id -> the roles each card holds for the keyword."""
    listed = {role: {} for role in ROLES}
    for item in row.cards:
        if item.get("role") in ROLES:
            listed[item["role"]][item.get("oracle_id")] = True
    patterns = {ENABLER: _compile(row.enabler_patterns), PAYOFF: _compile(row.payoff_patterns)}
    slugs = {ENABLER: set(row.enabler_oracle_tags), PAYOFF: set(row.payoff_oracle_tags)}
    return {c.oracle_id: _roles(c, row, listed, patterns, slugs) for c in cards}


def _tag(cards: list[DeckCard], row: AIKeyword, found: dict[str, set[str]]) -> None:
    for card in cards:
        for role in sorted(found[card.oracle_id]):
            card.tags.append(CardTag(row.id, role, AI))


def tag_candidates(cards: list[DeckCard], rows: list[AIKeyword], keywords: set[str]) -> None:
    """Tag cards outside the deck with the AI keywords apply() added for it."""
    for row in rows:
        if row.id in keywords:
            _tag(cards, row, _roles_of(cards, row))


def _roles(card: DeckCard, row: AIKeyword, listed: dict[str, dict[str, bool]],
           patterns: dict[str, list[re.Pattern]], slugs: dict[str, set[str]]) -> set[str]:
    """The roles this card holds for the keyword: listed by Oracle ID, matched by a pattern, carrying one of
    the role's Oracle Tags, or given by the card pass answer (card.ai_adds)."""
    text = (card.oracle_text or "").lower()
    found = set()
    for role in ROLES:
        if (listed[role].get(card.oracle_id) or any(p.search(text) for p in patterns[role])
                or card.oracle_tags & slugs[role] or (row.id, role) in card.ai_adds):
            found.add(role)
    return found


def apply(cards: list[DeckCard], rules: Rules, rows: list[AIKeyword]) -> tuple[Rules, list[dict]]:
    """Add the AI keywords to `cards`. Returns the rules with their keywords and relations, and a deck
    theme for each keyword added. The passed rules are never changed."""
    keywords: list[KeywordRule] = []
    themes: list[dict] = []
    relations: list[tuple[str, str]] = []
    weights: dict[frozenset[str], int] = {}
    payoff_links: set[str] = set()
    for row in rows:
        found = _roles_of(cards, row)
        in_deck = [c for c in cards if c.in_deck]
        payoffs = {c.oracle_id for c in in_deck if PAYOFF in found[c.oracle_id]}
        enablers = {c.oracle_id for c in in_deck if ENABLER in found[c.oracle_id]}
        if not any(p != e for p in payoffs for e in enablers):
            continue
        _tag(cards, row, found)
        keywords.append(KeywordRule(
            id=row.id, name=row.name, abbr=row.name[:2], color=COLOR, engine=True,
            definition=row.definition,
            enabler_patterns=[], payoff_patterns=[], oracle_tags=[], oracle_tag_role=ENABLER,
            exclude_types=[], group=GROUP, ai_generated=True,
            enabler_description=row.enabler_description, payoff_description=row.payoff_description,
        ))
        themes.append({"name": row.name, "keywords": [row.id]})
        relations.append((row.id, row.id))
        weights[frozenset((row.id,))] = DEFAULT_RELATION_WEIGHT
        payoff_links.add(row.id)

    if not keywords:
        return rules, []

    known = set(rules.keyword_ids()) | {k.id for k in keywords}
    seen: set[frozenset[str]] = set()
    for row in rows:
        if row.id not in payoff_links:
            continue
        for link in row.relations:
            other = link.get("keyword")
            pair = frozenset((row.id, other))
            if other == row.id or other not in known or pair in seen:
                continue
            weight = int(link.get("weight", DEFAULT_RELATION_WEIGHT))
            if weight not in (1, 2, 3):
                continue
            seen.add(pair)
            relations.append((row.id, other))
            weights[pair] = weight

    return dataclasses.replace(
        rules,
        keywords=rules.keywords + keywords,
        relations=rules.relations + relations,
        relation_weights={**rules.relation_weights, **weights},
        payoff_links=rules.payoff_links | payoff_links,
    ), themes
