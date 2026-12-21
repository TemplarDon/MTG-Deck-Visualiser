"""The card pass: check each card's mechanic tags with the cheap model, then escalate doubtful answers. Owned by Q2.

Flow for a job's oracle_ids:
  1. Load the cards and drop those with a stored result for this prompt version and the same oracle text hash.
     A forced job (payload "force": true, a re-check from the card's page or a deck) keeps every card.
  2. Send the rest to the card model in batches. A valid, high-confidence answer is saved at once.
     A low-confidence, invalid or missing answer goes to escalation; a low-confidence answer is kept as a fallback.
  3. Escalate those cards to the escalation model in batches. A valid answer is saved; an invalid one is skipped.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any

from llm.config import rules_dir
from llm.keywords import Keyword, ai_keyword, load_keywords
from llm.prompts import card_schema, card_system_prompt, card_user_message
from llm.types import CardInput, ChatResult, LLMClient, LLMError, Repo, UsageLog

REASON_WORDS = 15


@dataclass
class _Cleaned:
    """A validated answer for one card, before it gets its model, prompt version and time."""
    confirm: list[str]
    remove: list[str]
    add: list[dict[str, str]]
    note: str | None
    confidence: str


def run_card_pass(payload: dict[str, Any], *, settings, repo: Repo, client: LLMClient, usage_log: UsageLog,
                  job_id: int | None) -> dict[str, int]:
    """Check the tags of the cards in payload["oracle_ids"]. Returns counts of checked, saved, escalated, skipped."""
    ids = list(payload["oracle_ids"])
    cards = repo.load_cards(ids)
    if payload.get("force"):
        todo = cards
    else:
        stored = repo.current_card_results(ids, settings.card_prompt_version)
        todo = [c for c in cards if stored.get(c.oracle_id) != c.oracle_text_hash]
    keywords = _keyword_list(repo)
    run = _CardPass(keywords=keywords, settings=settings, repo=repo, client=client, usage_log=usage_log, job_id=job_id)
    return run.run(todo)


def _keyword_list(repo: Repo) -> list[Keyword]:
    """The curated keywords, then the enabled AI-made ones. An AI keyword with a curated id is left out."""
    curated = load_keywords(rules_dir())
    taken = {k.id for k in curated}
    made = [ai_keyword(row) for row in repo.enabled_ai_keywords() if row["id"] not in taken]
    return curated + made


class _CardPass:
    """One run of the card pass. Holds the prompts, the answers kept for fallback, and the counts."""

    def __init__(self, *, keywords: list[Keyword], settings, repo: Repo, client: LLMClient, usage_log: UsageLog,
                 job_id: int | None) -> None:
        self.settings = settings
        self.repo = repo
        self.client = client
        self.usage_log = usage_log
        self.job_id = job_id
        self.roles = {k.id: k.roles for k in keywords}
        self.system = card_system_prompt(keywords)
        self.schema = card_schema(list(self.roles))
        self.saved = 0
        # oracle_id -> (card, cleaned answer, model) for low-confidence cheap answers awaiting escalation.
        self.pending_low: dict[str, tuple[CardInput, _Cleaned, str]] = {}

    def run(self, todo: list[CardInput]) -> dict[str, int]:
        """Cheap pass, then escalation. Any failure saves the kept low-confidence answers before it propagates."""
        try:
            escalate = self._cheap_pass(todo)
        except Exception:
            self._keep_low_answers()
            raise
        if escalate:
            self._escalation_pass(escalate)
        return {
            "checked": len(todo),
            "saved": self.saved,
            "escalated": len(escalate),
            "skipped": len(todo) - self.saved,
        }

    def _cheap_pass(self, todo: list[CardInput]) -> list[CardInput]:
        """Ask the card model in batches; return the cards that need escalation."""
        escalate: list[CardInput] = []
        for batch in _chunks(todo, self.settings.batch_size):
            answers, model = self._ask("card", self.settings.models["card"], batch)
            for card in batch:
                cleaned = self._clean(answers.get(card.oracle_id), card)
                if cleaned is None:
                    escalate.append(card)
                elif cleaned.confidence == "low":
                    self.pending_low[card.oracle_id] = (card, cleaned, model)
                    escalate.append(card)
                else:
                    self._save(card, cleaned, model)
        return escalate

    def _escalation_pass(self, escalate: list[CardInput]) -> None:
        """Ask the escalation model. An invalid or missing answer is skipped; if the call fails, the cheap answers are kept."""
        for batch in _chunks(escalate, self.settings.batch_size):
            try:
                answers, model = self._ask("escalation", self.settings.models["escalation"], batch)
            except Exception:
                self._keep_low_answers()
                raise
            for card in batch:
                cleaned = self._clean(answers.get(card.oracle_id), card)
                if cleaned is not None:
                    self._save(card, cleaned, model)
                self.pending_low.pop(card.oracle_id, None)

    def _ask(self, purpose: str, model: str, batch: list[CardInput]) -> tuple[dict[str, Any], str]:
        """One model call for a batch, with its token counts logged. Returns answers by oracle_id, and the model."""
        result: ChatResult = self.client.chat_json(
            model=model,
            system=self.system,
            user=card_user_message(batch),
            schema_name="card_tags",
            schema=self.schema,
        )
        self.usage_log.record(purpose, result.model, result.usage, self.job_id)
        return _answers_by_id(result.data), result.model

    def _clean(self, entry: Any, card: CardInput) -> _Cleaned | None:
        """Validate one card's answer. None when it is invalid, or missing for this card."""
        if not isinstance(entry, dict) or entry.get("oracle_id") != card.oracle_id:
            return None
        baseline_ids = {b.get("keyword") for b in card.baseline}
        confirm = _id_list(entry.get("confirm"))
        remove = _id_list(entry.get("remove"))
        add = _added_tags(entry.get("add"), self.roles)
        note = entry.get("note")
        confidence = entry.get("confidence")
        if confirm is None or remove is None or add is None:
            return None
        if any(k not in self.roles for k in confirm) or any(k not in baseline_ids for k in remove):
            return None
        if note is not None and not isinstance(note, str):
            return None
        if confidence not in ("high", "low"):
            return None
        return _Cleaned(confirm=confirm, remove=remove, add=add, note=note, confidence=confidence)

    def _save(self, card: CardInput, cleaned: _Cleaned, model: str) -> None:
        """Save one valid result as a CardAITags dict."""
        result = {
            "oracle_id": card.oracle_id,
            "model": model,
            "prompt_version": self.settings.card_prompt_version,
            "confirm": cleaned.confirm,
            "remove": cleaned.remove,
            "add": cleaned.add,
            "note": cleaned.note,
            "confidence": cleaned.confidence,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        self.repo.save_card_result(result, card.oracle_text_hash, model)
        self.saved += 1
        self.pending_low.pop(card.oracle_id, None)

    def _keep_low_answers(self) -> None:
        """Save every kept low-confidence cheap answer that has not been replaced by an escalation answer."""
        for card, cleaned, model in list(self.pending_low.values()):
            self._save(card, cleaned, model)
        self.pending_low.clear()


def _chunks(items: list[CardInput], size: int) -> list[list[CardInput]]:
    return [items[i:i + size] for i in range(0, len(items), size)]


def _answers_by_id(data: dict[str, Any]) -> dict[str, Any]:
    """The per-card answers of one call, keyed by oracle_id. A malformed answer gives no entries."""
    cards = data.get("cards") if isinstance(data, dict) else None
    if not isinstance(cards, list):
        return {}
    return {c["oracle_id"]: c for c in cards if isinstance(c, dict) and isinstance(c.get("oracle_id"), str)}


def _id_list(value: Any) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
        return None
    return list(value)


def _added_tags(value: Any, roles: dict[str, tuple[str, ...]]) -> list[dict[str, str]] | None:
    """Validate added tags: known keyword, role allowed for it, reason trimmed to 15 words. None when invalid."""
    if not isinstance(value, list):
        return None
    added = []
    for item in value:
        if not isinstance(item, dict):
            return None
        keyword, role, reason = item.get("keyword"), item.get("role"), item.get("reason")
        if keyword not in roles or role not in roles[keyword] or not isinstance(reason, str):
            return None
        added.append({"keyword": keyword, "role": role, "reason": " ".join(reason.split()[:REASON_WORDS])})
    return added
