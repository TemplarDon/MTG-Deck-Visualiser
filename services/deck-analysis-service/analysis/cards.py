"""Load a deck's cards with their card data, baseline tags and bracket signals."""

from __future__ import annotations

from analysis import ai_tags
from analysis import rules as rules_module
from analysis.rules import Rules
from analysis.tagging import signals_for, tags_for
from analysis.types import DeckCard


class UnknownCardError(Exception):
    """Raised when a deck refers to an oracle_id that is not in card.cards."""

    def __init__(self, missing_ids: list[str]):
        self.missing_ids = list(missing_ids)
        super().__init__(f"unknown card oracle ids: {', '.join(self.missing_ids)}")


_CARDS_SQL = """
SELECT c.oracle_id, c.name, c.type_line, c.cmc, c.mana_cost, c.oracle_text,
       c.color_identity, c.game_changer, c.legal_commander, c.image_uris,
       COALESCE(array_agg(t.slug) FILTER (WHERE t.slug IS NOT NULL), '{}') AS oracle_tags
FROM card.cards c
LEFT JOIN card.card_oracle_tags co ON co.oracle_id = c.oracle_id
LEFT JOIN card.oracle_tags t ON t.id = co.tag_id
WHERE c.oracle_id = ANY(%s)
GROUP BY c.oracle_id
"""


class DeckCards(list):
    """The DeckCard list, plus what the AI changed on each card.

    reasons: oracle_id -> {(keyword, role): reason} for the tags the AI added.
    removed: oracle_id -> [{"keyword", "reason"}] for the baseline tags the AI removed.
    A list subclass, so every caller that treats it as a list keeps working.
    """

    def __init__(self, items=(), reasons=None, removed=None):
        super().__init__(items)
        self.reasons: dict[str, dict] = reasons or {}
        self.removed: dict[str, list[dict]] = removed or {}


def ai_reasons_for(deck_cards) -> dict[str, dict]:
    """oracle_id -> {(keyword, role): reason} for the AI-added tags of these cards ({} for a plain list)."""
    return dict(getattr(deck_cards, "reasons", None) or {})


def load_deck_cards(conn, inputs: list[tuple[str, int, str]], rules: Rules) -> DeckCards:
    """Build one DeckCard per input, in input order.

    inputs are (oracle_id, qty, board). Raises UnknownCardError if any oracle_id is not in card.cards.
    Baseline tags are merged with the card pass's AI answers (analysis/ai_tags.py).
    """
    if not inputs:
        return DeckCards()
    oracle_ids = [oid for oid, _, _ in inputs]
    rows = conn.execute(_CARDS_SQL, (list(set(oracle_ids)),)).fetchall()
    by_id = {row[0]: row for row in rows}

    missing = [oid for oid in dict.fromkeys(oracle_ids) if oid not in by_id]
    if missing:
        raise UnknownCardError(missing)

    tags = tags_for(conn, oracle_ids, rules)
    ai_results = ai_tags.load_ai_results(
        conn,
        [(oid, by_id[oid][5]) for oid in dict.fromkeys(oracle_ids)],
        ai_tags.current_prompt_version(rules_module.rules_dir()),
    )
    valid_keywords = rules.keyword_ids()
    reasons: dict[str, dict] = {}
    removed: dict[str, list[dict]] = {}
    cards: list[DeckCard] = []
    for oracle_id, qty, board in inputs:
        (_, name, type_line, cmc, mana_cost, oracle_text, color_identity,
         game_changer, legal_commander, image_uris, slugs) = by_id[oracle_id]
        type_line = type_line or ""
        oracle_text = oracle_text or ""
        slug_set = set(slugs)
        effective, card_reasons, card_removed = ai_tags.merge(
            tags[oracle_id], ai_results.get(oracle_id), valid_keywords
        )
        reasons[oracle_id] = card_reasons
        removed[oracle_id] = card_removed
        cards.append(DeckCard(
            oracle_id=oracle_id,
            name=name,
            qty=qty,
            board=board,
            type_line=type_line,
            cmc=float(cmc or 0.0),
            mana_cost=mana_cost or "",
            oracle_text=oracle_text,
            color_identity=list(color_identity or []),
            game_changer=bool(game_changer),
            legal_commander=bool(legal_commander),
            image_uris=image_uris,
            tags=effective,
            signals=signals_for(type_line, oracle_text, name, slug_set, rules),
        ))
    return DeckCards(cards, reasons=reasons, removed=removed)
