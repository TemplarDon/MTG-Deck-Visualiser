"""Command line for the ingest service.

  python -m ingest run [--source scryfall|tags|spellbook|all] [--force]
  python -m ingest verify

Exit status: 0 on success (or skipped), 1 on a failed run or failed checks.
"""

from __future__ import annotations

import argparse
import sys

from mtg_common.db import connect
from ingest import runner, verify


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="python -m ingest", description="MTG Deck Visualiser card data ingest.")
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("run", help="download what changed, load it, validate and swap")
    r.add_argument("--source", choices=["scryfall", "tags", "spellbook", "all"], default="all")
    r.add_argument("--force", action="store_true", help="reload even when the source is unchanged")
    sub.add_parser("verify", help="run the checks on the loaded card data")
    args = p.parse_args(argv)
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252

    if args.command == "run":
        run_id = runner.run(source=args.source, force=args.force, trigger="manual")
        if run_id is None:
            return 1
        conn = connect()
        try:
            status = runner.get_run(conn, run_id)["status"]
        finally:
            conn.close()
        print(f"run {run_id}: {status}")
        return 0 if status in ("success", "skipped") else 1

    conn = connect()
    try:
        ok = verify.verify(conn)
    finally:
        conn.close()
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
