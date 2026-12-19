"""Pair synergy strength: how strongly two linked cards work together. Pure functions, rules only (no AI).

Every synergy edge is one keyword link between two cards (see synergy.edges). This module scores each link and then
each card pair:

    link value = relation weight / 3            (config/rules/keywords.yaml, 1-3; tight pairs such as
                                                 sac outlet + death trigger are 3)
               x role fit                       (1.0 when one card enables and the other pays off, else 0.6)
               x engine factor of both cards    (1.0 for an engine, 0.35 for a one-shot card)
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
from dataclasses import dataclass

from mtg_common.analysis_models import Direction, LinkBreakdown, SynergyEdge

from analysis.rules import Rules, load_engine_rules
from analysis.types import ENABLER, PAYOFF, DeckCard, DeckCombo

COMBO_STRENGTH = 100
MAX_NON_COMBO = 90
ONE_SHOT_FACTOR = 0.35
LOOSE_FIT = 0.6
TOP_PARTNERS = 5
CURVE = 1.6

_REMINDER = re.compile(r"\([^)]*\)")


@dataclass(frozen=True)
class EngineCheck:
    """Whether a card is an engine, and the rule that says so (config/rules/engine.yaml)."""

    engine: bool
    source: str            # "card_type" | "oracle_tag" | "rules_text"
    label: str             # a short plain sentence
    match: str | None = None


def engine_check(card: DeckCard) -> EngineCheck:
    """A card is an engine when it can work again and again. Card type decides first, then Oracle Tags,
    then each line of rules text."""
    config = load_engine_rules()
    front = card.type_line.split(" // ")[0]
    for type_word in config["one_shot_types"]:
        if type_word in front:
            return EngineCheck(False, "card_type", f"{type_word}s are used once.", type_word)
    tags = config["engine_tags"]
    for slug in sorted(card.oracle_tags):
        if slug in tags["slugs"] or slug.startswith(tuple(tags["prefixes"])):
            return EngineCheck(True, "oracle_tag", "Scryfall tags it as working repeatedly.", slug)
    for raw in _REMINDER.sub("", card.oracle_text or "").split("\n"):
        line = raw.strip()
        if not line:
            continue
        for rule in config["line_rules"]:
            if re.search(rule["pattern"], line.lower()):
                if rule["engine"]:
                    return EngineCheck(True, "rules_text", rule["label"], line)
                break
        else:
            return EngineCheck(True, "rules_text", config["static_label"], line)
    return EngineCheck(False, "rules_text", config["one_shot_label"])


def is_engine(card: DeckCard) -> bool:
    return engine_check(card).engine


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
    breakdowns: list[LinkBreakdown] = []
    for e in edge_list:
        x, y = by_id[e.a], by_id[e.b]
        ra, rb = _roles(x, e.keyword_a), _roles(y, e.keyword_b)
        directions.append(direction(ra, rb))
        weight, fit = rules.relation_weight(e.keyword_a, e.keyword_b), role_fit(ra, rb)
        engine_a = 1.0 if engine[x.oracle_id] else ONE_SHOT_FACTOR
        engine_b = 1.0 if engine[y.oracle_id] else ONE_SHOT_FACTOR
        cost_a, cost_b = cost_factor(x), cost_factor(y)
        value = weight / 3 * fit * engine_a * engine_b * (cost_a + cost_b) / 2
        values[frozenset((e.a, e.b))].append(value)
        breakdowns.append(LinkBreakdown(
            relation_weight=weight, role_fit=fit, engine_a=engine_a, engine_b=engine_b,
            cost_a=round(cost_a, 2), cost_b=round(cost_b, 2), value=round(value, 3),
        ))

    strength: dict[frozenset[str], int] = {}
    for pair, vals in values.items():
        if pair in in_combo:
            strength[pair] = COMBO_STRENGTH
            continue
        total = sum(v * 0.5 ** i for i, v in enumerate(sorted(vals, reverse=True)))
        strength[pair] = scale(total)

    out: list[SynergyEdge] = []
    for e, d, b in zip(edge_list, directions, breakdowns):
        pair = frozenset((e.a, e.b))
        out.append(e.model_copy(update={
            "strength": strength[pair], "direction": d, "combo": pair in in_combo, "breakdown": b,
        }))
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
