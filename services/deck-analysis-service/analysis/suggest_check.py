"""Hidden-card check of the engine suggestions. Reads only, stores nothing and uses no AI.

  python -m analysis.suggest_check          (or: bash scripts/check-suggestions)

For one stored version per commander it prints the gaps and categories with their best cards and the cards to cut, then hides each engine card
(one that supports a theme by more than its card type) and ranks it among all candidates that support one. A low "top x%" means the ranking would have found the
deck's own cards. Then it slips random cards in the deck's colours into the deck, one at a time, and shows where
they land in the cut order: low is good, 50% is no better than chance. It is a check on the logic: never fit config/rules/suggestions.yaml to these decks.
"""

from __future__ import annotations

import random
import statistics
import sys
import time

from mtg_common import db as mtg_db
from mtg_common.analysis_models import AnalysisSettings

from analysis import rules as rules_module
from analysis import cuts, service, strength, suggest, synergy
from analysis.types import DeckCard


def _top_percent(value: float, others: list[float]) -> float:
    above = sum(1.0 if x > value else 0.5 if x == value else 0.0 for x in others)
    return 100 * above / len(others)


def hidden_cards(ready: suggest.Prepared, config: dict) -> dict[str, list[float]]:
    """How highly each hidden card ranks, by the suggestion score and by popularity alone."""
    ranks: dict[str, list[float]] = {}
    worst = max((x.edhrec_rank or 0 for x in ready.listings.values()), default=0)

    def scores(card, card_rank):
        support = suggest.theme_support(card, ready.themes, ready.theme_config)
        return (suggest.score(support, card_rank, worst, config), suggest.popularity(card_rank, worst)) if support else None

    pool = [s for c in ready.candidates if not c.is_land and (s := scores(c, ready.listings[c.oracle_id].edhrec_rank))]
    themed = {k for t in ready.theme_config["themes"] for k in t["keywords"]}
    for card in ready.deck:
        # A plain instant or artifact supports a theme by its type alone; only engine cards are hidden.
        if not any(t.keyword in themed and t.source != suggest.TYPE for t in card.tags):
            continue
        card_rank = ready.deck_ranks.get(card.oracle_id)
        if card.board == "commander" or card.is_land or not (mine := scores(card, card_rank)):
            continue
        for i, name in enumerate(("suggestions", "popularity")):
            ranks.setdefault(name, []).append(_top_percent(mine[i], [s[i] for s in pool]))
    return ranks


def stranger_positions(ready: suggest.Prepared, combos, config: dict, count: int = 25) -> list[float]:
    """How early each of some random cards would be cut, as a percentage of the deck's non-land cards. The cards
    are among the 5000 most played, so popularity alone does not give them away."""
    worst = max((x.edhrec_rank or 0 for x in ready.listings.values()), default=0)
    pool = sorted((c for c in ready.candidates
                   if not c.is_land and (ready.listings[c.oracle_id].edhrec_rank or worst) <= 5000), key=lambda c: c.oracle_id)
    out = []
    for stranger in random.Random(1).sample(pool, min(count, len(pool))):
        cards: list[DeckCard] = [*ready.deck, stranger]
        edges = strength.annotate(cards, synergy.edges(cards, ready.rules), ready.rules, combos)
        ranks = {**ready.deck_ranks, stranger.oracle_id: ready.listings[stranger.oracle_id].edhrec_rank}
        keep = suggest.keep_values(cards, edges, ranks, worst, ready.themes, ready.theme_config, config)
        own = [-keep[c.oracle_id] for c in ready.deck if not c.is_land and c.board != "commander"]
        out.append(_top_percent(-keep[stranger.oracle_id], own))
    return out


def check(conn, label: str, inputs: list[tuple[str, int, str]], rules) -> None:
    started = time.perf_counter()
    config = rules_module.load_suggestion_rules()
    ready = suggest.prepare(conn, inputs, rules)
    combos = service.matched_combos(conn, [c.oracle_id for c in ready.deck])
    allowed = suggest.bracket_guard(conn, ready.deck, combos, None, AnalysisSettings(extra_turn_threshold=2))
    gaps = suggest.find_gaps(ready.deck, ready.rules, ready.theme_config, ready.themes, config)
    scored = suggest.score_candidates(ready.candidates, ready.listings, ready.themes, ready.theme_config, config)
    ranked = suggest.rank_gaps(gaps, scored, config, allowed)
    categories = suggest.rank_categories(scored, config, allowed)
    seconds = time.perf_counter() - started
    mains = ", ".join(f"{t['name']} {t['percent']}%" for t in suggest.main_themes(ready.themes, config))
    print(f"\n== {label} ({seconds:.1f} s)\n   main themes: {mains}")
    for gap, items in ranked:
        print(f"   [{gap.theme}] {suggest.title(gap, config)}. {suggest.reason(gap, config)}\n      " + "; ".join(i.card.name for i in items[:6]))
    if not ranked:
        print("   no gaps")
    for category, items in categories:
        print(f"   {category['name']}: " + "; ".join(i.card.name for i in items[:5]))
    ranks = hidden_cards(ready, config)
    if ranks:
        print(f"   {len(ranks['suggestions'])} hidden cards, typical position: "
              + ", ".join(f"{name} top {statistics.median(v):.1f}%" for name, v in ranks.items()))
    edges = strength.annotate(ready.deck, synergy.edges(ready.deck, ready.rules), ready.rules, combos)
    worst = max((x.edhrec_rank or 0 for x in ready.listings.values()), default=0)
    keep = suggest.keep_values(ready.deck, edges, ready.deck_ranks, worst, ready.themes, ready.theme_config, config)
    print("   Jobs: " + ", ".join(f"{job} {n}" for job, n in suggest.job_counts(ready.deck, config).items()))
    factors = suggest.gap_factors(gaps, config)
    print("   Cuts: " + "; ".join(c.name for c in cuts.rank_cuts(ready.deck, combos, keep, set(), factors, config)))
    strangers = stranger_positions(ready, combos, config)
    print(f"   {len(strangers)} random cards, typical place in the cut order: first {statistics.median(strangers):.0f}%")


def main() -> int:
    rules = rules_module.load()
    with mtg_db.connect() as conn:
        conn.read_only = True
        seen = set()
        for version, cards in conn.execute(
                "SELECT deck_version_id, result->'cards' FROM analysis.deck_analysis ORDER BY deck_version_id DESC").fetchall():
            commander = " + ".join(c["name"] for c in cards if c["board"] == "commander")
            if commander and commander not in seen:
                seen.add(commander)
                check(conn, f"{commander} (version {version})", [(c["oracle_id"], c["qty"], c["board"]) for c in cards], rules)
    return 0


if __name__ == "__main__":
    sys.exit(main())
