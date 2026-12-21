"""Load the keyword list the AI may use, from config/rules/keywords.yaml. Owned by Q2.

Each keyword gets the roles the AI may give it: `enabler` if it has enabler patterns, or its oracle_tag_role or
types_role is enabler; `payoff` likewise. A keyword with no role at all may be either.

AI-made keywords (llm.ai_keywords, enabled rows) are offered to the card pass as well, via ai_keyword().
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

ROLES = ("enabler", "payoff")


@dataclass(frozen=True)
class Keyword:
    id: str
    name: str
    definition: str
    roles: tuple[str, ...]      # subset of ROLES, in ROLES order
    ai_made: bool = False       # True for a keyword from llm.ai_keywords, so the prompt can say so


def load_keywords(rules_dir: Path | str) -> list[Keyword]:
    """Read rules_dir/keywords.yaml and return the keywords in file order."""
    text = (Path(rules_dir) / "keywords.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(text) or {}
    return [_keyword(entry) for entry in data.get("keywords") or []]


def ai_keyword(row: dict[str, Any]) -> Keyword:
    """An enabled AI keyword (DbRepo.enabled_ai_keywords row) as a Keyword. Roles come from its patterns, Oracle
    Tags and listed cards; with none of those, both roles are allowed."""
    definition = " ".join(part for part in (
        row.get("definition") or "",
        f"Enabler: {row['enabler_description'].rstrip('.')}." if row.get("enabler_description") else "",
        f"Payoff: {row['payoff_description'].rstrip('.')}." if row.get("payoff_description") else "",
    ) if part)
    roles = tuple(role for role in ROLES if _ai_has_role(row, role)) or ROLES
    return Keyword(id=row["id"], name=row.get("name") or row["id"], definition=definition, roles=roles, ai_made=True)


def _ai_has_role(row: dict[str, Any], role: str) -> bool:
    return (bool(row.get(f"{role}_patterns")) or bool(row.get(f"{role}_oracle_tags"))
            or any(isinstance(c, dict) and c.get("role") == role for c in row.get("cards") or []))


def _keyword(entry: dict[str, Any]) -> Keyword:
    return Keyword(
        id=entry["id"],
        name=entry.get("name", entry["id"]),
        definition=entry.get("description") or entry.get("definition", ""),
        roles=_roles(entry),
    )


def _roles(entry: dict[str, Any]) -> tuple[str, ...]:
    """The roles the AI may assign; both when the rule gives none."""
    patterns = entry.get("patterns") or {}
    roles = tuple(role for role in ROLES if _rule_has_role(entry, patterns, role))
    return roles or ROLES


def _rule_has_role(entry: dict[str, Any], patterns: dict[str, Any], role: str) -> bool:
    return bool(patterns.get(role)) or entry.get("oracle_tag_role") == role or entry.get("types_role") == role
