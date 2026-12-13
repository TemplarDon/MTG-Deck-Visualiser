"""Checks on the loaded card data, ported from docs/archive/pipeline/scryfall_ingest.py verify() and run against Postgres.

Prints a [PASS] or [FAIL] line per check and returns True only when every check passes.
"""

from __future__ import annotations

import os

from psycopg import Connection


def _env_int(name: str, default: int) -> int:
    return int(os.environ.get(name, default))


def verify(conn: Connection) -> bool:
    ok = True

    def check(label: str, cond, detail="") -> None:
        nonlocal ok
        ok = ok and bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}{(': ' + str(detail)) if detail else ''}")

    def q(sql: str, params=None) -> list:
        return conn.execute(sql, params).fetchall()

    for source, updated, records in q(
        "SELECT source, bulk_updated_at, records FROM card.data_versions ORDER BY source"
    ):
        print(f"  {source}: {records} records, Scryfall version {updated}")

    min_cards = _env_int("MIN_CARDS", 25000)
    cards = q("SELECT count(*) FROM card.cards")[0][0]
    check("oracle cards loaded", cards >= min_cards, cards)
    prints = q("SELECT count(*) FROM card.printings")[0][0]
    check("printings loaded", prints > cards, prints)

    def lookup(name: str) -> list:
        """How deck parsing should resolve a name: exact full-name matches win; face names are the fallback."""
        rows = q(
            "SELECT c.name, n.is_exact FROM card.card_names n JOIN card.cards c USING (oracle_id) WHERE n.name = %s",
            (name.lower(),),
        )
        exact = sorted(r[0] for r in rows if r[1])
        return exact or sorted(r[0] for r in rows)

    expected = {
        "sol ring": ["Sol Ring"],
        "lightning bolt": ["Lightning Bolt"],  # not "Emeritus of Conflict // Lightning Bolt"
        "fire // ice": ["Fire // Ice"],
        "fire": ["Fire // Ice", "Start // Fire"],  # genuinely ambiguous: the parser must ask
        "delver of secrets": ["Delver of Secrets // Insectile Aberration"],
        "insectile aberration": ["Delver of Secrets // Insectile Aberration"],
        "bounty hunter": ["Bounty Hunter"],  # front_card helper cards reuse real names
        "cunning": ["Cunning"],
    }
    for name, want in expected.items():
        hits = lookup(name)
        check(f"name lookup '{name}' returns exactly {want}", hits == want, " | ".join(hits))

    dupes = q(
        "SELECT count(*) FROM (SELECT name FROM card.card_names WHERE is_exact GROUP BY name HAVING count(*) > 1) s"
    )[0][0]
    print(f"  full names shared by more than one card: {dupes}")
    doubled = q(
        "SELECT name FROM card.cards WHERE position(' // ' in name) > 0 "
        "AND split_part(name, ' // ', 1) = split_part(name, ' // ', 2) LIMIT 5"
    )
    check("no doubled names like 'X // X'", not doubled, ", ".join(r[0] for r in doubled))

    hit = q("SELECT name, image_uris->>'normal' FROM card.printings WHERE set_code = 'c21' AND collector_number = '263'")
    check("printing lookup 'Sol Ring (C21) 263'", hit and hit[0][0] == "Sol Ring", hit[0][0] if hit else "")
    check(
        "printing has image URL",
        hit and (hit[0][1] or "").startswith("https://cards.scryfall.io/"),
        hit[0][1] if hit else "",
    )

    kw = q("SELECT keywords FROM card.cards WHERE name = 'Serra Angel'")
    check("keywords present (Serra Angel)", kw and "Flying" in kw[0][0], kw[0][0] if kw else "")
    nkw = q("SELECT count(*) FROM card.cards WHERE cardinality(keywords) > 0")[0][0]
    print(f"  cards with at least one keyword: {nkw} of {cards}")

    ntags = q("SELECT count(*) FROM card.oracle_tags")[0][0]
    nlinks = q("SELECT count(*) FROM card.card_oracle_tags")[0][0]
    check("oracle tags loaded", ntags > 0 or nlinks > 0, f"{ntags} tags, {nlinks} card links")
    sol = q(
        """SELECT COALESCE(t.slug, t.label, ct.tag_id) || COALESCE(' (' || ct.weight || ')', '')
           FROM card.card_oracle_tags ct
           JOIN card.card_names n ON n.oracle_id = ct.oracle_id AND n.is_exact
           LEFT JOIN card.oracle_tags t ON t.id = ct.tag_id
           WHERE n.name = 'sol ring' LIMIT 15"""
    )
    check("Sol Ring has tags", sol, ", ".join(r[0] for r in sol))

    min_gc = _env_int("MIN_GC", 30)
    max_gc = _env_int("MAX_GC", 150)
    gc = q("SELECT count(*) FROM card.cards WHERE game_changer")[0][0]
    check(f"game changers flagged ({min_gc}-{max_gc})", min_gc <= gc <= max_gc, gc)

    if q("SELECT 1 FROM card.data_versions WHERE source = 'spellbook'"):
        min_combos = _env_int("MIN_COMBOS", 1000)
        combos = q("SELECT count(*) FROM card.combos")[0][0]
        check("combos loaded", combos > min_combos, combos)
    else:
        print("[PASS] combos loaded: skipped, spellbook was never loaded")

    print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    return ok
