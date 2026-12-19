"""Themes: the engine keywords a deck has enough cards for, with core and bridge cards and gaps. Pure functions.

A theme is an engine keyword (rules engine: true) held by enough synergy cards (themes.min_cards in thresholds.yaml).
"""

from __future__ import annotations

from mtg_common.analysis_models import Theme, ThemeGap, Themes

from analysis.deck import ids_by_name, synergy_cards
from analysis.rules import Rules, load_thresholds
from analysis.types import DeckCard

def _partners(keyword: str, rules: Rules) -> list[str]:
    """Other sides of every relation that includes keyword, in rules order, without repeats."""
    out: list[str] = []
    for a, b in rules.relations:
        if a == keyword:
            partner = b
        elif b == keyword:
            partner = a
        else:
            continue
        if partner != keyword and partner not in out:
            out.append(partner)
    return out


def themes(cards: list[DeckCard], rules: Rules) -> Themes:
    """The themes, sorted by card count (largest first; ties keep rules order), plus the count of cards outside any theme.
    """
    syn = synergy_cards(cards)
    min_cards = load_thresholds()["themes"]["min_cards"]
    engine_ids = [k.id for k in rules.keywords if k.engine]
    engine_set = set(engine_ids)

    found = []
    for kw in engine_ids:
        holders = [c for c in syn if kw in c.keywords()]
        if len(holders) < min_cards:
            continue
        core = [c for c in holders if c.keywords() & engine_set == {kw}]
        bridge = [c for c in holders if len(c.keywords() & engine_set) > 1]
        gaps = []
        for partner in _partners(kw, rules):
            have = sum(1 for c in syn if partner in c.keywords())
            if have < min_cards:
                gaps.append(ThemeGap(keyword=partner, have=have, need=min_cards))
        found.append((kw, holders, core, bridge, gaps))

    largest = max((len(holders) for _, holders, _, _, _ in found), default=0)
    theme_list = [
        Theme(
            keyword=kw,
            card_count=len(holders),
            strength=round(100 * len(holders) / largest),
            core_ids=ids_by_name(core),
            bridge_ids=ids_by_name(bridge),
            gaps=gaps,
        )
        for kw, holders, core, bridge, gaps in found
    ]
    theme_list.sort(key=lambda t: -t.card_count)

    outside = sum(1 for c in syn if not (c.keywords() & engine_set))
    return Themes(themes=theme_list, outside_count=outside)
