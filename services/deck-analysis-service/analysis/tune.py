"""Dry run of the power score: every saved deck scored with the config weights ("before") and with a
weights file ("after"). Stores nothing: the connection is read-only and the result is never passed to store().

  python -m analysis.tune                         current scores only
  python -m analysis.tune --weights tuned.yaml    before and after
  python -m analysis.tune --csv out.csv           also write the table as CSV

The app's analysis code runs through service.compute(), the same path as analyse(), so the numbers match.
The analysis role cannot read the app schema, so scripts/tune-power lists the saved decks (current version,
name, intent) in a --decks file. The cards of each come from its stored result in analysis.deck_analysis.
Without --decks every stored version is scored. A deck that fails is reported and skipped.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from mtg_common import db as mtg_db
from mtg_common.analysis_models import AnalyseRequest, AnalysisSettings, DeckCardInput, Intent

from analysis import rules as rules_module
from analysis import service
from analysis.power import SUBSCORE_NAMES

HEADER = ["deck", "total before", "total after", "change", "unclamped before", "unclamped after"]


# The app's default (services/hub-api-server/api/store.go). Older stored results have no threshold in their inputs.
DEFAULT_EXTRA_TURN_THRESHOLD = 2


def _request(row, intent: dict) -> AnalyseRequest:
    version_id, result, inputs = row
    threshold = inputs.get("extra_turn_threshold", DEFAULT_EXTRA_TURN_THRESHOLD)
    return AnalyseRequest(
        deck_version_id=version_id,
        cards=[DeckCardInput(oracle_id=c["oracle_id"], qty=c["qty"], board=c["board"]) for c in result["cards"]],
        intent=Intent(**intent),
        settings=AnalysisSettings(extra_turn_threshold=threshold),
    )


def _name(result: dict) -> str:
    """The commander's name, or the first card's name, to label the deck."""
    for card in result["cards"]:
        if card["board"] == "commander":
            return card["name"]
    return result["cards"][0]["name"] if result["cards"] else "(empty)"


def _signed(value: float) -> str:
    return f"{value:+.1f}" if value else "0.0"


def tune_all(conn, rules, before_weights: dict, after_weights: dict,
             decks: list[dict] | None = None) -> tuple[list[list[str]], list[str], int]:
    """One row per deck (text cells), notes for the warnings, and the number of decks that failed."""
    rows = conn.execute(
        "SELECT deck_version_id, result, inputs FROM analysis.deck_analysis ORDER BY deck_version_id"
    ).fetchall()
    table: list[list[str]] = []
    notes: list[str] = []
    failed = 0
    saved = {d["version_id"]: d for d in decks or []}
    if decks is not None:
        rows = [row for row in rows if row[0] in saved]
        for missing in saved.keys() - {row[0] for row in rows}:
            notes.append(f"skipped {saved[missing]['name']}: not analysed yet (open it in the app)")
    for row in rows:
        version_id, result, inputs = row
        deck = saved.get(version_id)
        label = deck["name"] if deck else f"{version_id} {_name(result)}"
        try:
            request = _request(row, deck["intent"] if deck else {})
            before, _ = service.compute(conn, request, rules, before_weights)
            after, _ = service.compute(conn, request, rules, after_weights)
            conn.rollback()  # end the read-only transaction; nothing was written
        except Exception as exc:  # one bad deck must not stop the run
            conn.rollback()
            failed += 1
            notes.append(f"FAILED {label}: {type(exc).__name__}: {exc}")
            continue
        if "extra_turn_threshold" not in inputs:
            notes.append(f"note {label}: no threshold in the stored inputs, used {DEFAULT_EXTRA_TURN_THRESHOLD}")
        stored = result.get("bracket", {}).get("estimate")
        if stored is not None and stored != before.bracket.estimate:
            notes.append(f"note {label}: stored bracket {stored}, now computed {before.bracket.estimate}")
        b, a = before.power, after.power
        after_subs = {s.id: s for s in a.subscores}
        cells = [label, f"{b.score:.1f}", f"{a.score:.1f}", _signed(round(a.score - b.score, 1)),
                 f"{b.raw_score:.1f}", f"{a.raw_score:.1f}"]
        for sub in b.subscores:
            cells.append(f"{sub.value:.1f}->{after_subs[sub.id].value:.1f}")
        table.append(cells)
    return table, notes, failed


def render(header: list[str], rows: list[list[str]]) -> list[str]:
    widths = [max(len(str(x)) for x in col) for col in zip(header, *rows)] if rows else [len(h) for h in header]
    fmt = lambda cells: "  ".join(str(c).ljust(w) for c, w in zip(cells, widths)).rstrip()  # noqa: E731
    return [fmt(header), fmt(["-" * w for w in widths])] + [fmt(r) for r in rows]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m analysis.tune", description=__doc__.split("\n")[0])
    parser.add_argument("--weights", help="power-weights YAML to score with (default: the config weights only)")
    parser.add_argument("--decks", help="JSON list of saved decks: version_id, name, intent")
    parser.add_argument("--csv", help="also write the table to this CSV file")
    args = parser.parse_args(argv)

    rules = rules_module.load()
    rules_module.check_required(rules)
    before_weights = rules_module.load_power_weights()
    after_weights = rules_module.load_power_weights(args.weights) if args.weights else before_weights

    conn = mtg_db.connect()
    conn.read_only = True  # the database refuses any write for this session
    try:
        decks = json.loads(Path(args.decks).read_text(encoding="utf-8")) if args.decks else None
        table, notes, failed = tune_all(conn, rules, before_weights, after_weights, decks)
    finally:
        conn.close()

    header = HEADER + list(SUBSCORE_NAMES.values())
    print("\n".join(render(header, table)))
    print(f"{len(table)} deck(s) scored, {failed} failed.")
    for note in notes:
        print(note, file=sys.stderr)

    if args.csv:
        with Path(args.csv).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(header)
            writer.writerows(table)
        print(f"wrote {args.csv}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
