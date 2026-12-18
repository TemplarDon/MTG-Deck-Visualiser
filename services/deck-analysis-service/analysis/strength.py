"""Pair synergy strength: how strongly two linked cards work together. Pure functions, rules only (no AI).

Every synergy edge is one keyword link between two cards (see synergy.edges). This module scores each link and then
each card pair:

    link value = relation weight / 3            (config/rules/keywords.yaml, 1-3; tight pairs such as
                                                 sac outlet + death trigger are 3)
               x role fit                       (1.0 when one card enables and the other pays off, else 0.6)
               x engine factor of both cards    (1.0 for an engine, 0.5 for a one-shot card)
               x cost factor, averaged          (cheap cards score higher; the commander counts as free)

    pair total    = v1 + v2/2 + v3/4 + ...                (the pair's link values, strongest first)
    pair strength = 90 x (1 - e^(-1.6 x total))            (one perfect link is 72; stacked links climb toward 90
                                                            without many pairs tying at the top)

A pair whose cards are both in a matched Commander Spellbook combo is set to 100, so combos always rank first.
Every edge of a pair carries the same strength; direction is set per edge.
"""

from __future__ import annotations

import math
import re
from collections import defaultdict

from mtg_common.analysis_models import Direction, SynergyEdge

from analysis.rules import Rules
from analysis.types import ENABLER, PAYOFF, DeckCard, DeckCombo

COMBO_STRENGTH = 100
MAX_NON_COMBO = 90
ONE_SHOT_FACTOR = 0.5
LOOSE_FIT = 0.6
TOP_PARTNERS = 5
CURVE = 1.6

_REMINDER = re.compile(r"\([^)]*\)")
_ACTIVATED = re.compile(r"^[^\"]*?:\s")              # "{T}, sacrifice a creature: ...", "+1: ..."
_KEYWORD_LINE = re.compile(r"^[a-z0-9 ,{}/+\-—']+$")  # "flying, haste", "ward {2}", "equip {1}"


def is_engine(card: DeckCard) -> bool:
    """True when the card can work again and again: a permanent with a trigger ("whenever", "at the beginning
    of"), an activated ability or a static ability. Instants, sorceries and permanents whose only text is an
    enters (or dies) trigger and keyword abilities are one-shot."""
    front = card.type_line.split(" // ")[0]
    if "Instant" in front or "Sorcery" in front:
        return False
    text = _REMINDER.sub("", (card.oracle_text or "").lower())
    for raw in text.split("\n"):
        line = raw.strip()
        if not line:
            continue
        if "whenever" in line or "at the beginning of" in line:
            return True
        if _ACTIVATED.match(line) and not line.startswith(("when ", "if ")):
            return True
        if line.startswith("when "):
            continue          # a one-time trigger, such as "when ~ enters"
        if _KEYWORD_LINE.match(line):
            continue          # keyword abilities only
        return True           # a static ability, such as "creatures you control get +1/+1"
    return False


def cost_factor(card: DeckCard) -> float:
    """1.0 for the commander and cards of mana value 2 or less, then 0.1 less per mana down to 0.6."""
    if card.board == "commander":
        return 1.0
    return max(0.6, min(1.0, 1.0 - 0.1 * (card.cmc - 2)))


def _roles(card: DeckCard, keyword: str) -> set[str]:
    return {t.role for t in card.tags if t.keyword == keyword}


def direction(ra: set[str], rb: set[str]) -> Direction:
    """a_to_b when a only enables and b only pays off; b_to_a the reverse; otherwise none."""
    if ra == {ENABLER} and rb == {PAYOFF}:
        return Direction.a_to_b
    if ra == {PAYOFF} and rb == {ENABLER}:
        return Direction.b_to_a
    return Direction.none


def role_fit(ra: set[str], rb: set[str]) -> float:
    """1.0 when one side can enable and the other can pay off, else LOOSE_FIT."""
    if (ENABLER in ra and PAYOFF in rb) or (PAYOFF in ra and ENABLER in rb):
        return 1.0
    return LOOSE_FIT


def combo_pairs(combos: list[DeckCombo]) -> set[frozenset[str]]:
    """Every pair of cards that appear together in a matched combo."""
    pairs: set[frozenset[str]] = set()
    for combo in combos:
        ids = list(dict.fromkeys(combo.oracle_ids))
        for i, a in enumerate(ids):
            for b in ids[i + 1:]:
                pairs.add(frozenset((a, b)))
    return pairs


def annotate(cards: list[DeckCard], edge_list: list[SynergyEdge], rules: Rules,
             combos: list[DeckCombo] | None = None) -> list[SynergyEdge]:
    """The same edges, in the same order, with strength, direction and combo set."""
    by_id = {c.oracle_id: c for c in cards}
    engine = {c.oracle_id: is_engine(c) for c in cards}
    in_combo = combo_pairs(combos or [])

    values: dict[frozenset[str], list[float]] = defaultdict(list)
    directions: list[Direction] = []
    for e in edge_list:
        x, y = by_id[e.a], by_id[e.b]
        ra, rb = _roles(x, e.keyword_a), _roles(y, e.keyword_b)
        directions.append(direction(ra, rb))
        value = (rules.relation_weight(e.keyword_a, e.keyword_b) / 3
                 * role_fit(ra, rb)
                 * (1.0 if engine[x.oracle_id] else ONE_SHOT_FACTOR)
                 * (1.0 if engine[y.oracle_id] else ONE_SHOT_FACTOR)
                 * (cost_factor(x) + cost_factor(y)) / 2)
        values[frozenset((e.a, e.b))].append(value)

    strength: dict[frozenset[str], int] = {}
    for pair, vals in values.items():
        if pair in in_combo:
            strength[pair] = COMBO_STRENGTH
            continue
        total = sum(v * 0.5 ** i for i, v in enumerate(sorted(vals, reverse=True)))
        strength[pair] = scale(total)

    out: list[SynergyEdge] = []
    for e, d in zip(edge_list, directions):
        pair = frozenset((e.a, e.b))
        out.append(e.model_copy(update={"strength": strength[pair], "direction": d, "combo": pair in in_combo}))
    return out


def scale(total: float) -> int:
    """A pair's summed link value as a 1-90 strength (a saturating curve, so stacked links rarely tie at 90)."""
    return max(1, round(MAX_NON_COMBO * (1 - math.exp(-CURVE * total))))


def partner_strengths(edge_list: list[SynergyEdge]) -> dict[str, dict[str, int]]:
    """{card: {partner: strength}} from edges that carry a strength."""
    out: dict[str, dict[str, int]] = defaultdict(dict)
    for e in edge_list:
        if e.a == e.b or e.strength is None:
            continue
        out[e.a][e.b] = max(out[e.a].get(e.b, 0), e.strength)
        out[e.b][e.a] = max(out[e.b].get(e.a, 0), e.strength)
    return out


def raw_score(partners: dict[str, int]) -> int:
    """The sum of a card's TOP_PARTNERS strongest partner strengths."""
    return sum(sorted(partners.values(), reverse=True)[:TOP_PARTNERS])
