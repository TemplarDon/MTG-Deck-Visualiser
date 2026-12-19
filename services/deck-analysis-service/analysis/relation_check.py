"""One-off check of the keyword relations against Commander Spellbook combos (MVP3 F4). Fixed data, no AI.

    docker compose exec -T deck-analysis-service python -m analysis.relation_check > docs/relation-check.md

Every pair of cards that share a combo counts once, however many combos they share. For two keywords,
"times chance" is how much more often such a pair holds them than a pair of combo cards picked at random would:
1x is chance, 3x is three times chance. The script only reports; it changes nothing.
"""

from __future__ import annotations

from collections import Counter, defaultdict

from mtg_common import db as mtg_db

from analysis import rules as rules_module

# A pair of keywords is proposed as a new relation from this many card pairs and this many times chance.
NEW_PAIRS, NEW_TIMES = 200, 4.0
# An existing relation has no support below this many card pairs or this many times chance.
WEAK_PAIRS, WEAK_TIMES = 20, 1.0
# Suggested weight by times chance, for a supported relation.
WEIGHT_3_TIMES, WEIGHT_2_TIMES = 4.0, 1.5


def count(combos: list[list[str]], keywords: dict[str, set[str]]):
    """(card pairs, {keyword pair: card pairs}, {keyword: card-pair ends}, {keyword pair: example ids})."""
    pairs: set[tuple[str, str]] = set()
    for cards in combos:
        ids = sorted(set(cards))
        pairs.update((a, b) for i, a in enumerate(ids) for b in ids[i + 1:])
    together: Counter = Counter()
    ends: Counter = Counter()
    example: dict = {}
    for x, y in sorted(pairs):
        kx, ky = keywords.get(x, set()), keywords.get(y, set())
        ends.update(kx)
        ends.update(ky)
        for key in {frozenset((a, b)) for a in kx for b in ky}:
            together[key] += 1
            example.setdefault(key, (x, y))
    return len(pairs), together, ends, example


def times_chance(key: frozenset, total: int, together: Counter, ends: Counter) -> float:
    names = sorted(key)
    a, b = names[0], names[-1]
    pa, pb = ends[a] / (2 * total), ends[b] / (2 * total)
    expected = total * (pa * pa if a == b else 2 * pa * pb)
    return together[key] / expected if expected else 0.0


def main() -> None:
    rules = rules_module.load()
    conn = mtg_db.connect()
    try:
        keywords: dict[str, set[str]] = defaultdict(set)
        for oracle_id, keyword in conn.execute("SELECT oracle_id, keyword FROM analysis.card_mechanics"):
            keywords[str(oracle_id)].add(keyword)
        combos: dict[str, list[str]] = defaultdict(list)
        for combo_id, oracle_id in conn.execute("SELECT combo_id, oracle_id FROM card.combo_cards"):
            combos[combo_id].append(str(oracle_id))
        names = {str(o): n for o, n in conn.execute("SELECT oracle_id, name FROM card.cards")}
    finally:
        conn.close()

    total, together, ends, example = count(list(combos.values()), keywords)
    name = {k.id: k.name for k in rules.keywords}
    engine = {k.id for k in rules.keywords if k.engine}

    def label(key) -> str:
        parts = sorted(key, key=lambda k: name[k])
        return f"{name[parts[0]]} + {name[parts[-1]]}"

    def cards(key) -> str:
        x, y = example[key]
        return f"{names.get(x, x)} with {names.get(y, y)}" if key in example else ""

    existing = {frozenset(r) for r in rules.relations}
    weak, changes = [], []
    for a, b in rules.relations:
        key = frozenset((a, b))
        n, score, weight = together[key], times_chance(key, total, together, ends), rules.relation_weight(a, b)
        if n < WEAK_PAIRS or score < WEAK_TIMES:
            weak.append((label(key), weight, n, score))
            continue
        suggested = 3 if score >= WEIGHT_3_TIMES else 2 if score >= WEIGHT_2_TIMES else 1
        # Combos can show a link is tighter than we thought. Their silence is no reason to loosen one.
        if suggested > weight:
            changes.append((label(key), a, b, weight, suggested, n, score))
    missing = sorted(
        ((times_chance(k, total, together, ends), together[k], k) for k in together
         if k not in existing and k <= engine and together[k] >= NEW_PAIRS),
        key=lambda row: (-row[0], label(row[2])),
    )
    missing = [row for row in missing if row[0] >= NEW_TIMES]

    out = [
        "# Keyword relations checked against Commander Spellbook combos", "",
        f"{len(combos):,} combos give {total:,} different card pairs. The app has {len(rules.relations)} relations. "
        "Nothing has been changed: `config/rules/keywords.yaml` changes only for the rows you approve.", "",
        "\"Times chance\" is how much more often two combo partners hold the two keywords than random pairing would give: "
        "6x means six times as often, and 1x means no more than luck. "
        "Combos are mostly infinite loops, so they say little about value synergies such as lifegain or "
        "go-wide payoffs. A relation with no support here is therefore listed but not proposed for removal.", "",
        f"## A. Proposed new relations ({len(missing)})", "",
        f"Engine keywords, at least {NEW_PAIRS} card pairs, at {NEW_TIMES:g}x chance or more.", "",
        "| # | Keywords | Card pairs | Times chance | Proposed weight | Example |", "| --- | --- | --- | --- | --- | --- |",
    ]
    out += [f"| A{i} | {label(k)} | {n:,} | {s:.1f}x | {3 if s >= 2 * NEW_TIMES else 2} | {cards(k)} |"
            for i, (s, n, k) in enumerate(missing, 1)]
    out += ["", f"## B. Proposed higher weights ({len(changes)})", "",
            "| # | Keywords | Weight now | Proposed | Card pairs | Times chance |", "| --- | --- | --- | --- | --- | --- |"]
    out += [f"| B{i} | {lbl} | {w} | {s} | {n:,} | {score:.1f}x |"
            for i, (lbl, _, _, w, s, n, score) in enumerate(changes, 1)]
    out += ["", f"## C. Relations the combos don't support ({len(weak)}, no change proposed)", "",
            "| Keywords | Weight | Card pairs | Times chance |", "| --- | --- | --- | --- |"]
    out += [f"| {lbl} | {w} | {n:,} | {score:.1f}x |" for lbl, w, n, score in weak]
    print("\n".join(out))


if __name__ == "__main__":
    main()
