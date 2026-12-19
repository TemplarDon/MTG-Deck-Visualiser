"""Synergy edges, link counts, scores, keyword map and focus graph. Pure functions.

An edge joins two different synergy cards when one holds keyword a, the other holds keyword b,
and {a, b} is a relation in the rules. See config/rules/keywords.yaml for how relations link cards.
"""

from __future__ import annotations

from mtg_common.analysis_models import (
    FocusGraph,
    FocusGroup,
    FocusNode,
    KeywordMap,
    KeywordPair,
    KeywordStat,
    SynergyEdge,
)

from analysis import strength
from analysis.deck import deck_cards, ids_by_name, synergy_cards
from analysis.rules import Rules
from analysis.types import ENABLER, PAYOFF, DeckCard


def _edge_sort_key(edge: SynergyEdge) -> tuple[str, str, str, str]:
    return (edge.a, edge.b, edge.keyword_a, edge.keyword_b)


def _feeds(x: DeckCard, y: DeckCard, keyword: str) -> bool:
    """One of the two pays the keyword off and the other supplies it."""
    return any(_has_role(p, keyword, PAYOFF) and _has_role(e, keyword, ENABLER) for p, e in ((x, y), (y, x)))


def edges(cards: list[DeckCard], rules: Rules) -> list[SynergyEdge]:
    """Every synergy edge, sorted by (a, b, keyword_a, keyword_b).

    Visiting each ordered pair (x, y) covers both directions of each unordered pair:
    for a relation (a, b), x holds a and y holds b gives SynergyEdge(a=x, b=y, keyword_a=a, keyword_b=b).
    """
    syn = synergy_cards(cards)
    held = {c.oracle_id: c.keywords() for c in syn}
    found: list[SynergyEdge] = []
    for x in syn:
        for y in syn:
            if x.oracle_id == y.oracle_id:
                continue
            for a, b in rules.relations:
                if a == b and x.oracle_id > y.oracle_id:
                    continue  # a same-keyword relation links each unordered pair once
                if a in held[x.oracle_id] and b in held[y.oracle_id]:
                    if a in rules.payoff_links and not _feeds(x, y, a):
                        continue
                    found.append(SynergyEdge(a=x.oracle_id, b=y.oracle_id, keyword_a=a, keyword_b=b))
    found.sort(key=_edge_sort_key)
    return found


def link_counts(cards: list[DeckCard], edge_list: list[SynergyEdge]) -> dict[str, int]:
    """Number of distinct other cards each deck card shares an edge with. Every deck card is a key."""
    neighbours: dict[str, set[str]] = {c.oracle_id: set() for c in deck_cards(cards)}
    for e in edge_list:
        if e.a == e.b:
            continue
        neighbours.setdefault(e.a, set()).add(e.b)
        neighbours.setdefault(e.b, set()).add(e.a)
    return {oracle_id: len(others) for oracle_id, others in neighbours.items()}


def scores(counts: dict[str, int], cards: list[DeckCard],
           edge_list: list[SynergyEdge] | None = None) -> dict[str, int]:
    """0-100 synergy score per deck card, relative to the best synergy card. Lands score 0.

    When the edges carry a strength (see analysis.strength), a card's raw score is the sum of its 5 strongest
    partner strengths, so a few tight partners beat many loose links. Otherwise (no edges given, or a stored
    result from before strengths existed) it is the link count.
    """
    syn = synergy_cards(cards)
    if edge_list and all(e.strength is not None for e in edge_list):
        partners = strength.partner_strengths(edge_list)
        raw = {c.oracle_id: strength.raw_score(partners.get(c.oracle_id, {})) for c in syn}
    else:
        raw = {c.oracle_id: counts.get(c.oracle_id, 0) for c in syn}
    top = max(raw.values(), default=0)
    result: dict[str, int] = {}
    for c in deck_cards(cards):
        if c.is_land or top == 0:
            result[c.oracle_id] = 0
        else:
            result[c.oracle_id] = round(raw.get(c.oracle_id, 0) / top * 100)
    return result


def _has_role(card: DeckCard, keyword: str, role: str) -> bool:
    return any(t.keyword == keyword and t.role == role for t in card.tags)


def keyword_map(cards: list[DeckCard], rules: Rules) -> KeywordMap:
    """Per-keyword card counts and per-relation pairings, over synergy cards."""
    syn = synergy_cards(cards)
    in_relation = {keyword for pair in rules.relations for keyword in pair}

    keyword_stats: list[KeywordStat] = []
    for kw in rules.keywords:
        holders = [c for c in syn if kw.id in c.keywords()]
        if not holders:
            continue
        keyword_stats.append(KeywordStat(
            keyword=kw.id,
            count=len(holders),
            enabler_count=sum(1 for c in holders if _has_role(c, kw.id, ENABLER)),
            payoff_count=sum(1 for c in holders if _has_role(c, kw.id, PAYOFF)),
            oracle_ids=ids_by_name(holders),
            in_rule=kw.id in in_relation,
        ))

    pair_list: list[KeywordPair] = []
    for a, b in rules.relations:
        a_cards = [c for c in syn if a in c.keywords()]
        b_cards = [c for c in syn if b in c.keywords()]
        if not a_cards or not b_cards:
            continue
        linked_pairs = {
            frozenset((x.oracle_id, y.oracle_id))
            for x in a_cards for y in b_cards
            if x.oracle_id != y.oracle_id and (a not in rules.payoff_links or _feeds(x, y, a))
        }
        pair_list.append(KeywordPair(
            a=a, b=b, weight=len(linked_pairs), a_ids=ids_by_name(a_cards), b_ids=ids_by_name(b_cards),
        ))
    return KeywordMap(keywords=keyword_stats, pairs=pair_list)


def _neighbours(oracle_id: str, edge_list: list[SynergyEdge]) -> set[str]:
    """Cards with an edge to oracle_id."""
    out: set[str] = set()
    for e in edge_list:
        if e.a == oracle_id and e.b != oracle_id:
            out.add(e.b)
        elif e.b == oracle_id and e.a != oracle_id:
            out.add(e.a)
    return out


def focus(cards: list[DeckCard], edge_list: list[SynergyEdge], center_id: str, depth: int = 1) -> FocusGraph:
    """The neighbourhood of one synergy card, to depth 1 or 2.

    Raises KeyError when center_id is not a synergy card (maybe-board and land cards included).
    """
    syn = synergy_cards(cards)
    by_id = {c.oracle_id: c for c in syn}
    if center_id not in by_id:
        raise KeyError(center_id)
    if depth not in (1, 2):
        raise ValueError("depth must be 1 or 2")

    counts = link_counts(cards, edge_list)
    score_of = scores(counts, cards, edge_list)

    depth_of: dict[str, int] = {center_id: 0}
    first_ring = _neighbours(center_id, edge_list)
    for oracle_id in first_ring:
        depth_of[oracle_id] = 1
    if depth == 2:
        for oracle_id in first_ring:
            for outer in _neighbours(oracle_id, edge_list):
                depth_of.setdefault(outer, 2)

    def shown(e: SynergyEdge) -> bool:
        if center_id in (e.a, e.b):
            return True
        return depth == 2 and {depth_of.get(e.a), depth_of.get(e.b)} == {1, 2}

    shown_edges = [e for e in edge_list if shown(e)]
    nodes = [
        FocusNode(oracle_id=oid, name=by_id[oid].name, depth=d, score=score_of[oid])
        for oid, d in depth_of.items()
    ]
    nodes.sort(key=lambda n: (n.depth, n.name, n.oracle_id))

    center = by_id[center_id]
    groups: list[FocusGroup] = []
    for kw in sorted(center.keywords()):
        linked: set[str] = set()
        for e in edge_list:
            if e.a == center_id and e.keyword_a == kw:
                linked.add(e.b)
            if e.b == center_id and e.keyword_b == kw:
                linked.add(e.a)
        if linked:
            groups.append(FocusGroup(keyword=kw, oracle_ids=ids_by_name([by_id[i] for i in linked])))

    centre_score = score_of.get(center_id, 0)
    rank = 1 + sum(1 for c in syn if score_of.get(c.oracle_id, 0) > centre_score)
    return FocusGraph(center=center_id, rank=rank, nodes=nodes, edges=shown_edges, groups=groups)
