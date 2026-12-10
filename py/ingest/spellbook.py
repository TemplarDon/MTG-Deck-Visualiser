"""Commander Spellbook variants: streaming parse and row builders for card.combos and card.combo_cards.

The variants file is large (about 800 MB), so it is read with ijson and never loaded whole.
"""

from __future__ import annotations

import gzip
from pathlib import Path

import ijson

COMBO_COLUMNS = ["id", "bracket_tag", "card_count", "mana_needed", "produces", "description", "popularity"]
COMBO_CARD_COLUMNS = ["combo_id", "oracle_id", "quantity", "must_be_commander"]


def _open_binary(path: Path):
    with open(path, "rb") as f:
        magic = f.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rb")
    return open(path, "rb")


def read_timestamp(path: Path):
    """The file's top-level "timestamp", read without parsing the rest of the file."""
    with _open_binary(path) as f:
        return next(ijson.items(f, "timestamp"), None)


def iter_variants(path: Path):
    """Yield each variant dict in the file's "variants" array."""
    with _open_binary(path) as f:
        yield from ijson.items(f, "variants.item")


def is_ok(v: dict) -> bool:
    """Only variants with status OK are loaded (drafts and other statuses are skipped)."""
    return v.get("status") == "OK"


def combo_row(v: dict) -> tuple:
    """One card.combos row, in COMBO_COLUMNS order."""
    produces = [
        p["feature"]["name"]
        for p in v.get("produces") or []
        if (p.get("feature") or {}).get("name")
    ]
    return (
        v["id"],
        v.get("bracketTag"),
        len(v.get("uses") or []),
        v.get("manaNeeded") or None,  # empty string becomes null
        produces,
        v.get("description"),
        v.get("popularity"),
    )


def combo_card_rows(v: dict) -> list:
    """card.combo_cards rows for one variant, in COMBO_CARD_COLUMNS order.

    Uses without an oracleId are skipped. If two uses share an oracle_id, one row is kept with the summed quantity.
    """
    totals: dict = {}  # oracle_id -> [quantity, must_be_commander]
    for use in v.get("uses") or []:
        oid = (use.get("card") or {}).get("oracleId")
        if not oid:
            continue
        entry = totals.setdefault(oid, [0, False])
        entry[0] += use.get("quantity", 1)
        entry[1] = entry[1] or bool(use.get("mustBeCommander"))
    return [(v["id"], oid, qty, must) for oid, (qty, must) in totals.items()]
