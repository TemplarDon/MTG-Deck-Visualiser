"""Prompts and JSON Schemas for the two AI tasks. Owned by Q2.

Prompts stay short and narrow. The card system prompt depends only on the keyword list, so providers can cache it.
The review user message is built only from the analysis dict it is given: nothing is added from outside it.
"""

from __future__ import annotations

import json
from typing import Any

from llm.keywords import Keyword
from llm.types import CardInput

CARD_TASK = (
    "You check mechanic tags for Magic: The Gathering cards played in Commander. For each card, say which "
    "baseline tags are correct (confirm), which are wrong (remove), and which tags from the list below are "
    "missing (add). Use only keyword ids from the list. Role is enabler (makes the resource or event happen) or "
    "payoff (benefits when it happens). Give each added tag a reason of 15 words or fewer. Write one plain "
    "sentence note on what the card does in Commander. Mark confidence low when the card's text is ambiguous "
    "for a tag. Keywords marked AI-made were proposed from this deck's themes; check them the same way."
)

REVIEW_TASK = (
    "Explain this Commander deck to its owner using only the analysis provided. Do not invent numbers that are "
    "not in the analysis. Write short paragraphs; bullet lines start with \"- \"."
)

SUMMARY_HEADINGS = [
    "Game plan",
    "How the themes fit",
    "Key engines and combos",
    "Three weak spots",
]

DEEP_HEADINGS = SUMMARY_HEADINGS + [
    "Cuts and adds toward your target bracket",
    "Mulligan and early turns",
]

REVIEW_TOP_CARDS = 15


# ---- card pass -------------------------------------------------------------------------------------------------

def card_system_prompt(keywords: list[Keyword]) -> str:
    """The card pass system prompt: the task, then one line per keyword (AI-made ones marked). Same keywords, same text."""
    lines = [f"{k.id}: {k.name} - {k.definition} ({', '.join(k.roles)})" + (" [AI-made]" if k.ai_made else "")
             for k in keywords]
    return CARD_TASK + "\n\nKeyword list (id: name - definition (roles)):\n" + "\n".join(lines)


def card_user_message(cards: list[CardInput]) -> str:
    """A compact JSON array, one object per card. The text hash and anything else is left out."""
    items = [
        {
            "oracle_id": c.oracle_id,
            "name": c.name,
            "type_line": c.type_line,
            "oracle_text": c.oracle_text,
            "baseline": c.baseline,
        }
        for c in cards
    ]
    return json.dumps(items, separators=(",", ":"), ensure_ascii=False)


def card_schema(keyword_ids: list[str]) -> dict[str, Any]:
    """Strict JSON Schema for one batch of card answers. Keyword ids are an enum."""
    keyword = {"type": "string", "enum": list(keyword_ids)}
    add_item = _object({
        "keyword": keyword,
        "role": {"type": "string", "enum": ["enabler", "payoff"]},
        "reason": {"type": "string"},
    })
    card = _object({
        "oracle_id": {"type": "string"},
        "confirm": {"type": "array", "items": keyword},
        "remove": {"type": "array", "items": keyword},
        "add": {"type": "array", "items": add_item},
        "note": {"type": ["string", "null"]},
        "confidence": {"type": "string", "enum": ["high", "low"]},
    })
    return _object({"cards": {"type": "array", "items": card}})


# ---- deck notes ------------------------------------------------------------------------------------------------

DECK_NOTE_TASK = (
    "For each card listed under cards, write what it does in this Commander deck, in one or two plain sentences of "
    "40 words or fewer. Say how it helps the game plan and which of its partners it works with. Use only the "
    "decklist, summary and card facts given. Do not invent cards, combos or numbers. If a card is only a utility "
    "piece here, say so."
)


def deck_note_message(deck_name: str, summary: list, decklist: list[str], cards: list[dict]) -> str:
    """The deck (the same for every batch, so providers can cache it), then this batch of cards."""
    payload = {"deck_name": deck_name, "summary": summary, "decklist": decklist, "cards": cards}
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def deck_note_schema() -> dict[str, Any]:
    note = _object({"oracle_id": {"type": "string"}, "note": {"type": "string"}})
    return _object({"notes": {"type": "array", "items": note}})


# ---- suggestion reasons ----------------------------------------------------------------------------------------

REASON_TASK = {
    "add": "Say what this card would do in this Commander deck, and any real drawback.",
    "cut": "Say why this card could be cut from this Commander deck, and what the deck would lose without it.",
}
REASON_RULES = (
    " Write one or two plain sentences, 45 words or fewer, to the deck's owner. Be specific: say how the card works "
    "with cards in the deck, or which of them already do the same. If the case is weak, say so. Use only the facts and "
    "card texts given, and read each text closely: check what an ability costs and who gets the result. When a card "
    "destroys, exiles or counters something, \"its controller\" is normally an opponent. Name only cards from "
    "decklist or suggested, spelled as given. Do not invent cards, combos or numbers, and do not mention the engine "
    "or these instructions."
)


def reason_schema() -> dict[str, Any]:
    return _object({"reason": {"type": "string"}})


# ---- keyword proposals -----------------------------------------------------------------------------------------

KEYWORD_TASK = (
    "You suggest new synergy keywords for one Magic: The Gathering Commander deck. A keyword is a mechanic that "
    "links cards: enablers make it happen, payoffs benefit from it. Propose at most 3 keywords, only for "
    "interactions the existing keywords miss, including card pairs in the deck that should link but do not. "
    "Use only the deck cards, existing keywords and oracle_tags given. For each proposal give: a short name; a "
    "one-sentence definition; what counts as an enabler and as a payoff; enabler_oracle_tags and payoff_oracle_tags, "
    "lists of the oracle_tags slugs that fit the enabler and the payoff (use only slugs from the list; where a "
    "proposal fits none, leave them empty); enabler_patterns and payoff_patterns, optional Python regular "
    "expressions matched against the lower-cased oracle text of each card (keep them specific; leave them empty "
    "when the oracle_tags say it); cards, the deck cards that fit, each with role enabler or payoff; relations, "
    "existing keyword ids it feeds, with weight 1-3; and a reason of 25 words or fewer. An empty proposals list is "
    "a good answer when the existing keywords already cover the deck."
)


def keyword_message(deck_name: str, cards: list[dict[str, Any]], existing: list[dict[str, str]],
                    oracle_tags: list[str] | None = None) -> str:
    """The deck cards with their current keywords and their oracle_tags slugs, the existing keywords (id, name,
    definition), then the oracle_tags slugs the proposals may use."""
    payload = {"deck_name": deck_name, "deck_cards": cards, "existing_keywords": existing,
               "oracle_tags": list(oracle_tags or [])}
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def keyword_schema() -> dict[str, Any]:
    """Strict JSON Schema: a list of at most 3 keyword proposals (the code enforces the limit)."""
    card = _object({
        "oracle_id": {"type": "string"},
        "role": {"type": "string", "enum": ["enabler", "payoff"]},
    })
    relation = _object({"keyword": {"type": "string"}, "weight": {"type": "integer"}})
    proposal = _object({
        "name": {"type": "string"},
        "definition": {"type": "string"},
        "enabler_description": {"type": "string"},
        "payoff_description": {"type": "string"},
        "enabler_oracle_tags": {"type": "array", "items": {"type": "string"}},
        "payoff_oracle_tags": {"type": "array", "items": {"type": "string"}},
        "enabler_patterns": {"type": "array", "items": {"type": "string"}},
        "payoff_patterns": {"type": "array", "items": {"type": "string"}},
        "cards": {"type": "array", "items": card},
        "relations": {"type": "array", "items": relation},
        "reason": {"type": "string"},
    })
    return _object({"proposals": {"type": "array", "items": proposal}})


# ---- deck review -----------------------------------------------------------------------------------------------

def review_headings(level: str) -> list[str]:
    """The section headings a review of this level must have, in order."""
    if level == "summary":
        return list(SUMMARY_HEADINGS)
    if level == "deep":
        return list(DEEP_HEADINGS)
    raise ValueError(f"unknown review level: {level!r}")


def review_system_prompt(level: str) -> str:
    """The review system prompt, with the exact headings the answer must use, in order."""
    headings = "\n".join(f"- {h}" for h in review_headings(level))
    return f"{REVIEW_TASK}\n\nWrite exactly these sections, in this order, with these headings:\n{headings}"


def review_schema(level: str) -> dict[str, Any]:
    """Strict JSON Schema: a list of {heading, body}; the heading is one of the level's headings."""
    heading = {"type": "string", "enum": review_headings(level)}
    section = _object({"heading": heading, "body": {"type": "string"}})
    return _object({"sections": {"type": "array", "items": section}})


def review_user_message(deck_name: str, analysis: dict[str, Any]) -> str:
    """The deck and its analysis as compact JSON. Card names replace ids; only values from `analysis` appear."""
    cards = analysis.get("cards") or []
    names = {c["oracle_id"]: c["name"] for c in cards}
    payload = {
        "deck_name": deck_name,
        "stats": _stats(analysis.get("stats") or {}),
        "bracket": _bracket(analysis.get("bracket") or {}, names),
        "power": _power(analysis.get("power") or {}, names),
        "themes": _themes(analysis.get("themes") or {}, names),
        "top_cards": _top_cards(cards),
        "health": [
            {"label": h["label"], "status": h["status"], "message": h["message"]}
            for h in analysis.get("health") or []
        ],
    }
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)


def _stats(stats: dict[str, Any]) -> dict[str, Any]:
    keys = ("total_cards", "lands", "nonlands", "avg_mana_value", "color_identity", "pips")
    return {k: stats[k] for k in keys if k in stats}


def _bracket(bracket: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    return {
        "estimate": bracket.get("estimate"),
        "estimate_name": bracket.get("estimate_name"),
        "target": bracket.get("target"),
        "over_by": bracket.get("over_by"),
        "cards_to_cut": _names(bracket.get("cards_to_cut") or [], names),
        "rules": [
            {"name": r["name"], "value": r["value"], "status": r["status"], "detail": r["detail"]}
            for r in bracket.get("rules") or []
        ],
        "unknowns": list(bracket.get("unknowns") or []),
    }


def _power(power: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    return {
        "score": power.get("score"),
        "band": power.get("band"),
        "subscores": [
            {"name": s["name"], "value": s["value"], "drivers": _names(s.get("drivers") or [], names)}
            for s in power.get("subscores") or []
        ],
    }


def _themes(themes: dict[str, Any], names: dict[str, str]) -> dict[str, Any]:
    return {
        "outside_count": themes.get("outside_count"),
        "themes": [
            {
                "keyword": t["keyword"],
                "card_count": t["card_count"],
                "strength": t["strength"],
                "core": _names(t.get("core_ids") or [], names),
                "bridge": _names(t.get("bridge_ids") or [], names),
                "gaps": [{"keyword": g["keyword"], "have": g["have"], "need": g["need"]} for g in t.get("gaps") or []],
            }
            for t in themes.get("themes") or []
        ],
    }


def _top_cards(cards: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The highest synergy scores first (ties by name). Maybe-board cards are left out."""
    counted = [c for c in cards if c.get("board") != "maybe"]
    ranked = sorted(counted, key=lambda c: (-c["score"], c["name"]))[:REVIEW_TOP_CARDS]
    return [
        {
            "name": c["name"],
            "score": c["score"],
            "keywords": [f"{t['keyword']} ({t['role']})" for t in c.get("tags") or []],
        }
        for c in ranked
    ]


def _names(oracle_ids: list[str], names: dict[str, str]) -> list[str]:
    """Card names for ids; ids not in the analysis cards are dropped."""
    return [names[i] for i in oracle_ids if i in names]


def _object(properties: dict[str, Any]) -> dict[str, Any]:
    """A strict object schema: every property required, no extra keys."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }
