"""Suggestion reasons: why one suggested card is worth adding, or one deck card could be cut, in a sentence or two.

Only written when the user asks, one card at a time, up to a daily limit shared by everyone (llm.yaml). The engine
chooses the cards; the AI only explains. It is given the engine's facts, the card's text and the deck cards closest
to it. An answer that names a card outside the deck and the suggestions is refused.
"""

from __future__ import annotations

import json
from typing import Any

from llm.prompts import REASON_RULES, REASON_TASK, reason_schema
from llm.types import CardInput, LLMClient, LLMError, UsageLog

KIND = "suggestion_reason"
SIMILAR_CARDS = 8
TOP_PARTNERS = 4
MAX_WORDS = 90      # twice what is asked for; longer means the model ignored the task


def state(decklist_hash: str, *, settings, repo) -> dict[str, Any]:
    """The explanations so far and how many can still be asked for today (SuggestionReasons in common.yaml)."""
    limit = settings.reason_daily_limit
    out = {"status": "on", "daily_limit": limit, "left": max(0, limit - repo.reasons_used_today()),
           "reasons": repo.suggestion_reasons(decklist_hash, settings.reason_prompt_version)}
    if not settings.enabled:
        return {**out, "status": "off", "left": 0, "message": settings.off_message}
    if out["left"] == 0:
        out["message"] = f"All {limit} AI explanations for today are used. The count starts again at midnight UTC."
    return out


def request(payload: dict[str, Any], *, settings, repo) -> dict[str, Any]:
    """Queue one explanation if it is needed and allowed, then return the state."""
    if settings.enabled:
        repo.enqueue_reason(payload["deck_version_id"], payload, settings.reason_prompt_version, settings.reason_daily_limit)
    return state(payload["decklist_hash"], settings=settings, repo=repo)


def _roles(card: CardInput) -> set[tuple[str, str]]:
    """What the card does. Its card type alone says too little to call two cards alike."""
    return {(t["keyword"], t["role"]) for t in card.baseline if t["source"] != "type"}


def related(card: CardInput, deck: list[CardInput], analysis: dict[str, Any]) -> list[CardInput]:
    """The deck cards that do most of the same things, then the ones the card works with best."""
    others = [c for c in deck if c.oracle_id != card.oracle_id and "Land" not in c.type_line]
    shared = {c.oracle_id: len(_roles(c) & _roles(card)) for c in others}
    similar = sorted((c for c in others if shared[c.oracle_id]), key=lambda c: (-shared[c.oracle_id], c.name))[:SIMILAR_CARDS]
    strength: dict[str, int] = {}
    for e in analysis.get("edges") or []:
        if card.oracle_id in (e["a"], e["b"]):
            other = e["b"] if e["a"] == card.oracle_id else e["a"]
            strength[other] = max(strength.get(other, 0), e.get("strength") or 0)
    partners = sorted((c for c in others if strength.get(c.oracle_id) and c not in similar),
                      key=lambda c: (-strength[c.oracle_id], c.name))[:TOP_PARTNERS]
    return similar + partners


def message(payload: dict[str, Any], card: CardInput, deck: list[CardInput], summary: list) -> str:
    def text(c: CardInput) -> dict[str, str]:
        return {"name": c.name, "type_line": c.type_line, "oracle_text": c.oracle_text}

    return json.dumps({
        "deck_name": payload["deck_name"],
        "commander": [c["name"] for c in payload["analysis"].get("cards") or [] if c.get("board") == "commander"],
        "main_themes": payload["main_themes"],
        "summary": summary,
        "card": text(card),
        "facts": payload["facts"],
        "related_deck_cards": [text(c) for c in related(card, deck, payload["analysis"])],
        "decklist": [c.name for c in deck],
        "suggested": payload["suggested"],
    }, separators=(",", ":"), ensure_ascii=False)


def strangers(text: str, allowed: list[str], repo) -> list[str]:
    """Names of real cards in the text that are neither in the deck nor suggested."""
    known = {part for name in allowed for part in (name, *name.split(" // "))}
    for name in sorted(known, key=len, reverse=True):
        text = text.replace(name, "~")
    return repo.card_names_in(text)


def run_reason(payload: dict[str, Any], *, settings, repo, client: LLMClient, usage_log: UsageLog,
               job_id: int | None) -> None:
    """Write one explanation. An answer that breaks the rules raises, and the worker tries again later."""
    side, oracle_id = payload["side"], payload["oracle_id"]
    ids = [c["oracle_id"] for c in payload["analysis"].get("cards") or [] if c.get("board") != "maybe"]
    cards = {c.oracle_id: c for c in repo.load_cards([oracle_id, *ids])}
    if oracle_id not in cards:
        raise LLMError("the card to explain is not in the card data")
    deck = [cards[i] for i in dict.fromkeys(ids) if i in cards]
    review = repo.get_review(payload["decklist_hash"], "summary", settings.review_prompt_version)
    result = client.chat_json(
        model=settings.models["summary"],   # the card model misread costs and who gets what in trials
        system=REASON_TASK[side] + REASON_RULES,
        user=message(payload, cards[oracle_id], deck, review["sections"] if review else []),
        schema_name="suggestion_reason",
        schema=reason_schema(),
    )
    usage_log.record("reason", result.model, result.usage, job_id)
    answer = result.data.get("reason") if isinstance(result.data, dict) else None
    text = " ".join(answer.split()) if isinstance(answer, str) else ""
    if not text or len(text.split()) > MAX_WORDS:
        raise LLMError("the explanation was empty or far too long")
    names = [cards[oracle_id].name, *(c.name for c in deck), *payload["suggested"]]
    if unknown := strangers(text, names, repo):
        raise LLMError(f"the explanation named cards outside the deck: {', '.join(unknown)}")
    repo.save_reason(payload["decklist_hash"], side, oracle_id, settings.reason_prompt_version, result.model, text)
