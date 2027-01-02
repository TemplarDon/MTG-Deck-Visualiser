"""Oracle tags that look like trivia and are in none of the lists of config/rules/oracle-tags.yaml.

Run after the card data brings new tags: bash scripts/check-oracle-tags. Reads only and stores nothing. Put each tag
it lists in `skip` (about a card's printing, name or history) or in `keep` (about what the card does).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from mtg_common import db

from analysis import oracle_tags, rules


@dataclass(frozen=True)
class Report:
    undecided: list          # tags that look like trivia and are in no list, most cards first
    gone: list[str]          # slugs in skip or keep that no card has any more
    skipped: int             # tags the lists leave out


def check(found: dict, config: dict) -> Report:
    """Pure: the report for these tags (slug -> oracle_tags._Tag) and these rules."""
    hints = re.compile("|".join(f"(?:{h})" for h in config.get("review_hints") or []), re.IGNORECASE)
    listed = set(config.get("skip") or []) | set(config.get("keep") or [])
    undecided = [t for t in found.values() if t.slug not in listed and not oracle_tags.skipped(t.slug)
                 and hints.pattern and hints.search(f"{t.slug.replace('-', ' ')} {t.description}")]
    return Report(undecided=sorted(undecided, key=lambda t: (-t.cards, t.slug)),
                  gone=sorted(s for s in listed if s not in found),
                  skipped=sum(oracle_tags.skipped(s) for s in found))


def main() -> None:
    conn = db.connect()
    report = check(oracle_tags.tags(conn), rules.load_oracle_tag_rules())
    print(f"{report.skipped} tags left out by config/rules/oracle-tags.yaml.")
    if report.gone:
        print("\nIn the lists but no card has them any more (remove them):")
        for slug in report.gone:
            print(f"  {slug}")
    if not report.undecided:
        print("\nNo undecided tags look like trivia.")
        return
    print(f"\n{len(report.undecided)} tags look like trivia and are in no list. Put each in skip or keep:")
    for t in report.undecided:
        print(f"  {t.slug} ({t.cards} cards): {t.description[:90]}")


if __name__ == "__main__":
    main()
