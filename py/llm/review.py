"""The deck review: one model call that explains the deck from its analysis. Owned by Q2.

A review is cached by decklist hash, level and prompt version. A stored review is returned without a call.
"""

from __future__ import annotations

from typing import Any

from llm.prompts import review_headings, review_schema, review_system_prompt, review_user_message
from llm.types import Budget, LLMClient, LLMError, Repo

MAX_OUTPUT_TOKENS = {"summary": 1500, "deep": 4000}


def run_review(payload: dict[str, Any], *, settings, repo: Repo, client: LLMClient, budget: Budget,
               job_id: int | None) -> dict[str, Any]:
    """Make the review for payload's level, unless one is stored already. Returns the stored review, or {"sections": n}."""
    level = payload["level"]
    decklist_hash = payload["decklist_hash"]
    headings = review_headings(level)
    stored = repo.get_review(decklist_hash, level, settings.review_prompt_version)
    if stored is not None:
        return stored

    purpose = level                     # "summary" or "deep": picks the model and the budget rule
    budget.check(purpose)
    result = client.chat_json(
        model=settings.models[purpose],
        system=review_system_prompt(level),
        user=review_user_message(payload["deck_name"], payload["analysis"]),
        schema_name=f"deck_review_{level}",
        schema=review_schema(level),
        max_output_tokens=MAX_OUTPUT_TOKENS[level],
    )
    budget.record(purpose, result.model, result.usage, job_id)
    sections = _checked_sections(result.data, headings)
    repo.save_review(decklist_hash, level, settings.review_prompt_version, result.model, sections)
    return {"sections": len(sections)}


def _checked_sections(data: dict[str, Any], headings: list[str]) -> list[dict[str, str]]:
    """The answer's sections, which must have exactly these headings in this order. Otherwise LLMError."""
    raw = data.get("sections") if isinstance(data, dict) else None
    if not isinstance(raw, list) or not all(isinstance(s, dict) for s in raw):
        raise LLMError("review answer has no sections list")
    if [s.get("heading") for s in raw] != headings:
        raise LLMError(f"review headings differ from {headings}")
    if not all(isinstance(s.get("body"), str) for s in raw):
        raise LLMError("review section without a text body")
    return [{"heading": s["heading"], "body": s["body"]} for s in raw]
