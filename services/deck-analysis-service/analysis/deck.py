"""Per-deck stats, card groups and health checks. Pure functions: no database, no HTTP.

Deck cards are commander and main board cards (maybe-board cards are ignored everywhere here).
Synergy cards are deck cards that are not lands.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from mtg_common.analysis_models import (
    CurvePoint,
    DeckStats,
    HealthCheck,
    Id,
    Pips,
    Status2,
)

from analysis.rules import load_thresholds
from analysis.types import DeckCard

WUBRG = ["W", "U", "B", "R", "G"]
GROUP_TYPES = ["Creature", "Planeswalker", "Battle", "Artifact", "Enchantment", "Instant", "Sorcery"]
PIP_COLOURS = {"W", "U", "B", "R", "G", "C"}
SYMBOL_RE = re.compile(r"\{([^}]*)\}")


def deck_cards(cards: list[DeckCard]) -> list[DeckCard]:
    """Commander and main cards."""
    return [c for c in cards if c.in_deck]


def synergy_cards(cards: list[DeckCard]) -> list[DeckCard]:
    """Deck cards that are not lands."""
    return [c for c in deck_cards(cards) if not c.is_land]


def card_group(card: DeckCard) -> str:
    """The stack group for a card: Commander, Land, the first matching type, or Other."""
    if card.board == "commander":
        return "Commander"
    if card.is_land:
        return "Land"
    front_face_words = card.type_line.split(" // ")[0].split()
    for group in GROUP_TYPES:
        if group in front_face_words:
            return group
    return "Other"


def pip_counts(mana_cost: str) -> Counter:
    """Coloured pips in one mana cost. Hybrid symbols count each colour; numbers, X and Phyrexian P are ignored."""
    counts: Counter = Counter()
    for symbol in SYMBOL_RE.findall(mana_cost):
        for part in symbol.split("/"):
            if part in PIP_COLOURS:
                counts[part] += 1
    return counts


def stats(cards: list[DeckCard]) -> DeckStats:
    """Totals, curve, pips and colour identity over deck cards, weighted by quantity."""
    deck = deck_cards(cards)
    spells = [c for c in deck if not c.is_land]
    total = sum(c.qty for c in deck)
    lands = sum(c.qty for c in deck if c.is_land)
    spell_qty = sum(c.qty for c in spells)
    avg_mv = round(sum(c.cmc * c.qty for c in spells) / spell_qty, 2) if spell_qty else 0.0

    buckets = [0] * 8
    for c in spells:
        buckets[min(int(c.cmc), 7)] += c.qty
    curve = [CurvePoint(mv=mv, count=buckets[mv]) for mv in range(8)]

    pips: Counter = Counter()
    for c in deck:
        for colour, n in pip_counts(c.mana_cost).items():
            pips[colour] += n * c.qty

    commander_identity: set[str] = set()
    for c in deck:
        if c.board == "commander":
            commander_identity.update(c.color_identity)

    return DeckStats(
        total_cards=total,
        lands=lands,
        nonlands=total - lands,
        avg_mana_value=avg_mv,
        curve=curve,
        pips=Pips(W=pips["W"], U=pips["U"], B=pips["B"], R=pips["R"], G=pips["G"], C=pips["C"]),
        color_identity=[x for x in WUBRG if x in commander_identity],
    )


@dataclass(frozen=True)
class LandRange:
    """The healthy land range for one deck, and the curve numbers it came from."""

    target: int
    low: int
    high: int
    avg_mana_value: float
    high_curve_share: float


def land_range(cards: list[DeckCard], deck_stats: DeckStats | None = None) -> LandRange:
    """The land range for a deck, from its average mana value and share of expensive spells.

    Target = round(base + per_mana_value * avg), +1 if the share of non-land cards at mana value
    5 or more is at least high_curve_share, clamped to [min, max]. Range = target +/- spread.
    Both the health check and the power mana base sub-score use this.
    """
    cfg = load_thresholds()["lands"]
    stats_ = deck_stats or stats(cards)
    spells = synergy_cards(cards)
    spell_qty = sum(c.qty for c in spells)
    high_qty = sum(c.qty for c in spells if c.cmc >= 5)
    high_share = high_qty / spell_qty if spell_qty else 0.0
    avg = stats_.avg_mana_value

    target = math.floor(cfg["base"] + cfg["per_mana_value"] * avg + 0.5)  # half up, not banker's rounding
    if high_share >= cfg["high_curve_share"]:
        target += 1
    target = max(cfg["min"], min(cfg["max"], target))
    spread = cfg["spread"]
    return LandRange(
        target=target, low=target - spread, high=target + spread,
        avg_mana_value=avg, high_curve_share=round(high_share, 2),
    )


def ids_by_name(cards: list[DeckCard]) -> list[str]:
    """The cards' oracle ids, sorted by card name."""
    return [c.oracle_id for c in sorted(cards, key=lambda c: (c.name, c.oracle_id))]


def health(cards: list[DeckCard], deck_stats: DeckStats) -> list[HealthCheck]:
    """The deck health checks, in a fixed order."""
    deck = deck_cards(cards)
    limits = load_thresholds()["health"]
    return [
        _card_count_check(deck_stats),
        _land_count_check(deck_stats, land_range(cards, deck_stats)),
        _colour_identity_check(deck),
        _keyword_count_check(Id.ramp, "Ramp", "ramp", "ramp", deck, limits["ramp_min"]),
        _keyword_count_check(Id.draw, "Card draw", "draw", "card draw", deck, limits["draw_min"]),
        _keyword_count_check(Id.removal, "Removal", "removal", "removal", deck, limits["removal_min"]),
        _legality_check(deck),
    ]


def _card_count_check(deck_stats: DeckStats) -> HealthCheck:
    total = deck_stats.total_cards
    if total == 100:
        status, message = Status2.pass_, "The deck has 100 cards."
    else:
        status = Status2.fail
        message = f"The deck has {total} cards; Commander decks have exactly 100."
    return HealthCheck(id=Id.card_count, label="Cards", status=status, message=message, oracle_ids=[])


def _land_count_check(deck_stats: DeckStats, lr: LandRange) -> HealthCheck:
    lands = deck_stats.lands
    avg = f"an average mana value of {lr.avg_mana_value:.1f}"
    if lands < lr.low:
        status, message = Status2.warn, f"{lands} lands is low; {avg} suggests {lr.low} to {lr.high}."
    elif lands > lr.high:
        status, message = Status2.warn, f"{lands} lands is high; {avg} suggests {lr.low} to {lr.high}."
    else:
        status, message = Status2.pass_, f"{lands} lands, within {lr.low} to {lr.high} for {avg}."
    return HealthCheck(id=Id.land_count, label="Lands", status=status, message=message, oracle_ids=[])


def _colour_identity_check(deck: list[DeckCard]) -> HealthCheck:
    commanders = [c for c in deck if c.board == "commander"]
    label = "Colour identity"
    if not commanders:
        return HealthCheck(
            id=Id.color_identity, label=label, status=Status2.warn,
            message="No commander, so colour identity can't be checked.", oracle_ids=[],
        )
    allowed: set[str] = set()
    for c in commanders:
        allowed.update(c.color_identity)
    offenders = sorted((c for c in deck if not set(c.color_identity) <= allowed), key=lambda c: c.name)
    if offenders:
        names = ", ".join(c.name for c in offenders)
        return HealthCheck(
            id=Id.color_identity, label=label, status=Status2.fail,
            message=f"Outside the commander's colour identity: {names}.",
            oracle_ids=[c.oracle_id for c in offenders],
        )
    return HealthCheck(
        id=Id.color_identity, label=label, status=Status2.pass_,
        message="Every card fits the commander's colour identity.", oracle_ids=[],
    )


def _keyword_count_check(
    check_id: Id, label: str, keyword: str, phrase: str, deck: list[DeckCard], minimum: int,
) -> HealthCheck:
    """Counts non-land deck cards with a keyword; warns below the minimum."""
    counted = sorted(
        (c for c in deck if not c.is_land and keyword in c.keywords()), key=lambda c: c.name,
    )
    n = len(counted)
    if n >= minimum:
        status, message = Status2.pass_, f"{n} cards with {phrase}, meeting the target of {minimum}."
    else:
        status, message = Status2.warn, f"{n} cards with {phrase}; aim for {minimum} or more."
    return HealthCheck(
        id=check_id, label=label, status=status, message=message,
        oracle_ids=[c.oracle_id for c in counted],
    )


def _legality_check(deck: list[DeckCard]) -> HealthCheck:
    illegal = sorted((c for c in deck if not c.legal_commander), key=lambda c: c.name)
    if illegal:
        names = ", ".join(c.name for c in illegal)
        return HealthCheck(
            id=Id.legality, label="Commander legality", status=Status2.fail,
            message=f"Not legal in Commander: {names}.", oracle_ids=[c.oracle_id for c in illegal],
        )
    return HealthCheck(
        id=Id.legality, label="Commander legality", status=Status2.pass_,
        message="Every card is legal in Commander.", oracle_ids=[],
    )
