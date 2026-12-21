"""Rule-based power score: six sub-scores (0-10) combined into a weighted average, then clamped
to the band for the bracket estimate. There is no official power scale; this is a rough guide.

Pure functions. Weights and inputs come from config/rules/power-weights.yaml (via load_power_weights()).
"""

from __future__ import annotations

from analysis.deck import LandRange, land_range
from analysis.types import PAYOFF, DeckCard, DeckCombo
from mtg_common.analysis_models import Band, Id2, Power, PowerSubscore, Source2

MAX_DRIVERS = 5

SUBSCORE_NAMES = {
    Id2.speed: "Speed",
    Id2.consistency: "Consistency",
    Id2.interaction: "Interaction",
    Id2.win_power: "Win power",
    Id2.mana_base: "Mana base",
    Id2.resilience: "Resilience",
}


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _cap(value: float) -> float:
    """Sub-scores live in 0-10."""
    return _clamp(value, 0.0, 10.0)


def _distinct(cards: list[DeckCard]) -> list[DeckCard]:
    """Deck cards only (commander and main), each distinct card once, ignoring qty."""
    seen: dict[str, DeckCard] = {}
    for card in cards:
        if card.in_deck and card.oracle_id not in seen:
            seen[card.oracle_id] = card
    return list(seen.values())


def _ids(cards: list[DeckCard]) -> list[str]:
    return [c.oracle_id for c in cards]


def _with_keyword(cards: list[DeckCard], keyword: str) -> list[DeckCard]:
    return [c for c in cards if keyword in c.keywords()]


def _merge_drivers(*groups: list[str]) -> list[str]:
    """Concatenate id groups in priority order, drop repeats, keep the first MAX_DRIVERS."""
    out: list[str] = []
    for group in groups:
        for oid in group:
            if oid not in out:
                out.append(oid)
    return out[:MAX_DRIVERS]


def _speed(deck: list[DeckCard], inputs: dict) -> tuple[float, list[str]]:
    """Curve score from average mana value of non-land cards, plus points per ramp card."""
    spells = [c for c in deck if not c.is_land]
    avg = sum(c.cmc for c in spells) / len(spells) if spells else 0.0
    mv = inputs["avg_mana_value"]
    best, worst = mv["best"], mv["worst"]
    if avg <= best:
        curve = 10.0
    elif avg >= worst:
        curve = 0.0
    else:
        curve = 10.0 * (worst - avg) / (worst - best)
    ramp = _with_keyword(deck, "ramp")
    value = _cap(curve + inputs["ramp_per_card"] * len(ramp))
    return value, _ids(ramp)


def _consistency(deck: list[DeckCard], inputs: dict) -> tuple[float, list[str]]:
    tutors = _with_keyword(deck, "tutor")
    draws = _with_keyword(deck, "draw")
    value = _cap(inputs["tutor_per_card"] * len(tutors) + inputs["draw_per_card"] * len(draws))
    return value, _merge_drivers(_ids(tutors), _ids(draws))


def _interaction(deck: list[DeckCard], inputs: dict) -> tuple[float, list[str]]:
    removal = _with_keyword(deck, "removal")
    wipes = _with_keyword(deck, "wipe")
    value = _cap(inputs["removal_per_card"] * len(removal) + inputs["wipe_per_card"] * len(wipes))
    return value, _merge_drivers(_ids(removal), _ids(wipes))


def _win_power(deck: list[DeckCard], combos: list[DeckCombo], inputs: dict) -> tuple[float, list[str]]:
    two = [c for c in combos if c.card_count == 2]
    longer = [c for c in combos if c.card_count >= 3]
    gcs = [c for c in deck if c.game_changer]
    payoffs = [c for c in deck if any(t.role == PAYOFF for t in c.tags)]
    non_land = [c for c in deck if not c.is_land]
    density = len(payoffs) / len(non_land) if non_land else 0.0
    value = _cap(
        inputs["two_card_combo"] * len(two)
        + inputs["other_combo"] * len(longer)
        + inputs["game_changer"] * len(gcs)
        + inputs["payoff_density"] * density
    )
    combo_ids = [oid for c in two + longer for oid in c.oracle_ids]
    return value, _merge_drivers(combo_ids, _ids(gcs), _ids(payoffs))


def _mana_base(deck: list[DeckCard], lr: LandRange) -> float:
    """10 when the land count (qty-weighted) is in the deck's land range; minus 2 per land outside it."""
    lands = sum(c.qty for c in deck if c.is_land)
    if lr.low <= lands <= lr.high:
        return 10.0
    distance = lr.low - lands if lands < lr.low else lands - lr.high
    return _cap(10.0 - 2.0 * distance)


def _resilience(deck: list[DeckCard], inputs: dict) -> tuple[float, list[str]]:
    recursion = _with_keyword(deck, "recursion")
    return _cap(inputs["recursion_per_card"] * len(recursion)), _ids(recursion)


def _subscores(deck: list[DeckCard], combos: list[DeckCombo], weights: dict,
               lr: LandRange) -> list[PowerSubscore]:
    inputs = weights["inputs"]
    results = {
        Id2.speed: _speed(deck, inputs["speed"]),
        Id2.consistency: _consistency(deck, inputs["consistency"]),
        Id2.interaction: _interaction(deck, inputs["interaction"]),
        Id2.win_power: _win_power(deck, combos, inputs["win_power"]),
        Id2.mana_base: (_mana_base(deck, lr), []),
        Id2.resilience: _resilience(deck, inputs["resilience"]),
    }
    out: list[PowerSubscore] = []
    for sub_id, (value, drivers) in results.items():
        out.append(PowerSubscore(
            id=sub_id,
            name=SUBSCORE_NAMES[sub_id],
            value=round(_cap(value), 1),
            weight=weights["weights"][sub_id.value],
            drivers=drivers[:MAX_DRIVERS],
        ))
    return out


def score(cards: list[DeckCard], combos: list[DeckCombo], bracket_estimate: int,
          weights: dict) -> Power:
    """Weighted average of the six sub-scores, clamped into the band for the bracket estimate."""
    deck = _distinct(cards)
    subscores = _subscores(deck, combos, weights, land_range(cards))
    total_weight = sum(s.weight for s in subscores)
    raw = sum(s.value * s.weight for s in subscores) / total_weight if total_weight else 0.0
    raw = round(raw, 1)
    bands = weights["bands"][bracket_estimate]
    band = Band(min=bands["min"], max=bands["max"])
    final = round(_clamp(raw, band.min, band.max), 1)
    return Power(score=final, raw_score=raw, band=band, subscores=subscores, source=Source2.rules)
