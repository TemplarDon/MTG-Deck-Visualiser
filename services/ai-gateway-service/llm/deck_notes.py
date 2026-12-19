"""Deck notes: one or two sentences on what each card does in one decklist.

The general note on a card comes from the card pass (llm.card_llm_tags, written once per card and shared by
every deck). Here the cheap card model is given that note, the decklist, the deck summary and the card's top
partners. A note is stored per decklist with a "basis", the hash of what it was written from, so it is only
written again when the card's general note, keywords or top partners change.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from llm.prompts import deck_note_message, deck_note_schema, DECK_NOTE_TASK
from llm.types import LLMClient, LLMError, UsageLog

TOP_PARTNERS = 5
NOTE_WORDS = 60
KIND = "deck_notes"


def card_items(analysis: dict[str, Any], general: dict[str, str]) -> list[dict[str, Any]]:
    """What the model is told about each card: commander and main board, basic lands left out."""
    cards = [c for c in analysis.get("cards") or [] if c.get("board") != "maybe"]
    names = {c["oracle_id"]: c["name"] for c in cards}
    partners: dict[str, dict[str, int]] = {}
    for e in analysis.get("edges") or []:
        a, b, strength = e["a"], e["b"], e.get("strength") or 0
        if a == b or a not in names or b not in names:
            continue
        for one, other in ((a, b), (b, a)):
            found = partners.setdefault(one, {})
            found[other] = max(found.get(other, 0), strength)
    items = []
    for c in cards:
        if "Basic" in c.get("type_line", ""):
            continue
        linked = partners.get(c["oracle_id"], {})
        top = sorted(linked, key=lambda i: (-linked[i], names[i]))[:TOP_PARTNERS]
        items.append({
            "oracle_id": c["oracle_id"],
            "name": c["name"],
            "type_line": c.get("type_line", ""),
            "general_note": general.get(c["oracle_id"], ""),
            "keywords": sorted({f"{t['keyword']} ({t['role']})" for t in c.get("tags") or []}),
            "partners": [names[i] for i in top],
        })
    return items


def basis(item: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def _general_notes(analysis: dict[str, Any], repo, settings) -> dict[str, str]:
    ids = [c["oracle_id"] for c in analysis.get("cards") or []]
    stored = repo.stored_card_tags(ids, settings.card_prompt_version)
    return {oracle_id: result.get("note") or "" for oracle_id, (_, result) in stored.items()}


def plan(analysis: dict[str, Any], decklist_hash: str, repo, settings) -> tuple[list[dict], list[dict], list[dict]]:
    """(items, the stored notes of cards in this deck, the items whose note is missing or out of date)."""
    items = card_items(analysis, _general_notes(analysis, repo, settings))
    stored = repo.deck_notes(decklist_hash, settings.note_prompt_version)
    notes = [{"oracle_id": i["oracle_id"], "note": stored[i["oracle_id"]]["note"],
              "model": stored[i["oracle_id"]]["model"]} for i in items if i["oracle_id"] in stored]
    missing = [i for i in items
               if i["oracle_id"] not in stored or stored[i["oracle_id"]]["basis"] != basis(i)]
    return items, notes, missing


def request(payload: dict[str, Any], *, settings, repo) -> tuple[str, list[dict]]:
    """The notes so far and their state (queued, ready or failed), queueing what is missing."""
    _, notes, missing = plan(payload["analysis"], payload["decklist_hash"], repo, settings)
    if not missing:
        return "ready", notes
    wanted = {i["oracle_id"]: basis(i) for i in missing}
    job = repo.notes_job(payload["decklist_hash"])
    if job is not None:
        status, asked, failed_recently = job
        if status in ("queued", "running"):
            return "queued", notes
        if status == "failed" and failed_recently:
            return "failed", notes
        # A finished job that was already asked for exactly these: the model left them out. Don't ask again.
        if status == "done" and all(asked.get(k) == v for k, v in wanted.items()):
            return "ready", notes
    repo.enqueue_notes(payload["deck_version_id"], {**payload, "wanted": wanted})
    return "queued", notes


def run_deck_notes(payload: dict[str, Any], *, settings, repo, client: LLMClient, usage_log: UsageLog,
                   job_id: int | None) -> dict[str, int]:
    """Write the missing notes of the payload's decklist, a batch at a time."""
    analysis, decklist_hash = payload["analysis"], payload["decklist_hash"]
    items, _, missing = plan(analysis, decklist_hash, repo, settings)
    review = repo.get_review(decklist_hash, "summary", settings.review_prompt_version)
    summary = review["sections"] if review else []
    decklist = [i["name"] for i in items]
    model = settings.models["card"]
    saved = 0
    for start in range(0, len(missing), settings.batch_size):
        batch = missing[start:start + settings.batch_size]
        result = client.chat_json(
            model=model,
            system=DECK_NOTE_TASK,
            user=deck_note_message(payload["deck_name"], summary, decklist, batch),
            schema_name="deck_notes",
            schema=deck_note_schema(),
        )
        usage_log.record("notes", result.model, result.usage, job_id)
        answers = result.data.get("notes") if isinstance(result.data, dict) else None
        by_id = {a["oracle_id"]: a.get("note") for a in answers or []
                 if isinstance(a, dict) and isinstance(a.get("oracle_id"), str)}
        written = 0
        for item in batch:
            note = by_id.get(item["oracle_id"])
            if isinstance(note, str) and note.strip():
                repo.save_deck_note(decklist_hash, item["oracle_id"], settings.note_prompt_version,
                                    basis(item), result.model, " ".join(note.split()[:NOTE_WORDS]))
                written += 1
        if not written:
            raise LLMError("deck notes answer had no usable note")
        saved += written
    return {"saved": saved}
