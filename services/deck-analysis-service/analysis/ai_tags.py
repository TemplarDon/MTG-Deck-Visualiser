"""AI tags: merge the card pass's answers into a card's baseline tags.

Effective tags = baseline tags, minus the keywords the AI removed, plus the (keyword, role) pairs the AI added.
Added tags get source "ai" and their reason. Nothing here calls the AI: this module only reads
llm.card_llm_tags, which the llm service writes.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Iterable
from pathlib import Path

import psycopg
import yaml

from analysis.types import ENABLER, PAYOFF, CardTag

log = logging.getLogger("analysis.ai_tags")

AI = "ai"
REMOVED_REASON = "Judged not to apply by the AI"
ROLES = (ENABLER, PAYOFF)

_AI_SQL = """
SELECT oracle_id, oracle_text_hash, result
FROM llm.card_llm_tags
WHERE oracle_id = ANY(%s) AND prompt_version = %s
"""


def current_prompt_version(rules_dir: Path | str) -> str:
    """The card pass prompt version from config/rules/llm.yaml (card_pass.prompt_version)."""
    body = yaml.safe_load((Path(rules_dir) / "llm.yaml").read_bytes())
    return body["card_pass"]["prompt_version"]


def oracle_text_hash(oracle_text: str | None) -> str:
    """Same rule as llm.card_llm_tags.oracle_text_hash: sha256 hex of the oracle text ('' when null)."""
    return hashlib.sha256((oracle_text or "").encode()).hexdigest()


def load_ai_results(conn, cards: list[tuple[str, str | None]], prompt_version: str) -> dict[str, dict]:
    """The stored AI result (CardAITags as a dict) for each card that has one for this prompt version.

    cards are (oracle_id, oracle_text). A result counts only when its oracle_text_hash matches the
    card's current oracle text, so an errata makes it stale. Any database error (for example the llm
    schema missing) is logged and gives {}, so analysis never fails because of the AI.
    """
    if not cards:
        return {}
    hashes = {oracle_id: oracle_text_hash(text) for oracle_id, text in cards}
    try:
        # The savepoint keeps a failed query from aborting the caller's transaction.
        with conn.transaction():
            rows = conn.execute(_AI_SQL, (list(hashes), prompt_version)).fetchall()
    except psycopg.Error as exc:
        log.warning("AI tags unavailable, analysing with baseline tags only: %s", exc)
        return {}
    return {
        oracle_id: result
        for oracle_id, stored_hash, result in rows
        if hashes.get(oracle_id) == stored_hash
    }


def merge(baseline: list[CardTag], ai: dict | None, valid_keywords: Iterable[str]
          ) -> tuple[list[CardTag], dict[tuple[str, str], str], list[dict]]:
    """Apply one card's AI result to its baseline tags.

    valid_keywords: keyword ids in rules order (pass rules.keyword_ids(), a list). Its order sorts the
    result, and an add whose keyword is not in it is ignored (an older rules file).

    Returns (effective tags, reasons for AI-added tags keyed by (keyword, role), removed as
    [{"keyword", "reason"}], one entry per keyword actually removed from the baseline).
    """
    if not ai:
        return list(baseline), {}, []

    keywords = list(valid_keywords)
    known = set(keywords)
    order = {keyword: i for i, keyword in enumerate(keywords)}

    remove = set(ai.get("remove") or [])
    removed = [
        {"keyword": keyword, "reason": REMOVED_REASON}
        for keyword in dict.fromkeys(t.keyword for t in baseline if t.keyword in remove)
    ]
    tags = [t for t in baseline if t.keyword not in remove]

    reasons: dict[tuple[str, str], str] = {}
    present = {(t.keyword, t.role) for t in tags}
    for item in ai.get("add") or []:
        keyword = item.get("keyword")
        role = item.get("role")
        if keyword not in known or role not in ROLES or (keyword, role) in present:
            continue
        tags.append(CardTag(keyword, role, AI))
        reasons[(keyword, role)] = (item.get("reason") or "").strip()
        present.add((keyword, role))

    tags.sort(key=lambda t: (order.get(t.keyword, len(order)), 0 if t.role == ENABLER else 1))
    return tags, reasons, removed
