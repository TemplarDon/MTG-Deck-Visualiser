"""Load a deck's cards with their card data, baseline tags and bracket signals."""

from __future__ import annotations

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


def load_deck_cards(conn, inputs: list[tuple[str, int, str]], rules: Rules) -> list[DeckCard]:
    """Build one DeckCard per input, in input order.

    inputs are (oracle_id, qty, board). Raises UnknownCardError if any oracle_id is not in card.cards.
    """
    if not inputs:
        return []
    oracle_ids = [oid for oid, _, _ in inputs]
    rows = conn.execute(_CARDS_SQL, (list(set(oracle_ids)),)).fetchall()
    by_id = {row[0]: row for row in rows}

    missing = [oid for oid in dict.fromkeys(oracle_ids) if oid not in by_id]
    if missing:
        raise UnknownCardError(missing)

    tags = tags_for(conn, oracle_ids, rules)
    cards: list[DeckCard] = []
    for oracle_id, qty, board in inputs:
        (_, name, type_line, cmc, mana_cost, oracle_text, color_identity,
         game_changer, legal_commander, image_uris, slugs) = by_id[oracle_id]
        type_line = type_line or ""
        oracle_text = oracle_text or ""
        slug_set = set(slugs)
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
            tags=tags[oracle_id],
            signals=signals_for(type_line, oracle_text, name, slug_set, rules),
        ))
    return cards
