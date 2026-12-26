"""Deck themes: each card adds points to the themes its keywords belong to (config/rules/themes.yaml),
and a theme's percentage is its share of all theme points."""

from __future__ import annotations

from analysis import deck
from analysis.types import PAYOFF, DeckCard


def points_for(tag, points: dict) -> int:
    if tag.role == PAYOFF:
        return points["payoff"]
    return points["type" if tag.source == "type" else "enabler"]


def deck_themes(cards: list[DeckCard], config: dict) -> list[dict]:
    """Themes with any points, biggest first: {name, percent, points, card_count}. Commander and main
    cards only, lands left out. The percentages add up to 100."""
    of_keyword: dict[str, list[str]] = {}
    for theme in config["themes"]:
        for keyword in theme["keywords"]:
            of_keyword.setdefault(keyword, []).append(theme["name"])

    totals: dict[str, float] = {}
    counts: dict[str, int] = {}
    for card in deck.deck_cards(cards):
        if deck.card_group(card) == "Land":
            continue
        roles: dict[str, dict[str, int]] = {}
        for tag in card.tags:
            for name in of_keyword.get(tag.keyword, []):
                best = roles.setdefault(name, {})
                best[tag.role] = max(best.get(tag.role, 0), points_for(tag, config["points"]))
        for name, best in roles.items():
            # A card that both supplies and pays off a theme pays itself off: the lesser role
            # counts only a small share.
            top, *rest = sorted(best.values(), reverse=True)
            value = top + config["self_payoff_share"] * sum(rest)
            if card.board == "commander":
                value *= config["commander_multiplier"]
            totals[name] = totals.get(name, 0) + value * card.qty
            counts[name] = counts.get(name, 0) + card.qty

    total = sum(totals.values())
    if not total:
        return []
    order = [t["name"] for t in config["themes"]]
    ranked = sorted(totals, key=lambda n: (-totals[n], order.index(n)))
    # Largest remainder, so the rounded figures still add up to 100.
    percent = {n: int(totals[n] * 100 // total) for n in ranked}
    spare = 100 - sum(percent.values())
    for n in sorted(ranked, key=lambda n: -(totals[n] * 100 % total))[:spare]:
        percent[n] += 1
    return [{"name": n, "percent": percent[n], "points": totals[n], "card_count": counts[n]} for n in ranked]
