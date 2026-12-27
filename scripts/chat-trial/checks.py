"""What code can check about an answer: card names, legality and colours, and figures."""

from __future__ import annotations

import re

from data import Deck

BOLD = re.compile(r"\*\*(.+?)\*\*")
WORD = re.compile(r"[\w'\u2019\-,]+|//")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")


def cards_named(deck: Deck, text: str) -> dict[str, str]:
    """oracle_id -> name for every real card of two or more words in the text, plus any bold one."""
    found = {}
    for line in text.splitlines():
        words = [(m.start(), m.end()) for m in WORD.finditer(line)]
        i = 0
        while i < len(words):
            for n in range(min(8, len(words) - i), 1, -1):
                chunk = line[words[i][0]:words[i + n - 1][1]].rstrip(",").removesuffix("'s").removesuffix("\u2019s")
                card = deck.index.find(chunk) if chunk[:1].isupper() else None
                if card:
                    found[card] = deck.index.names[card]
                    i += n - 1
                    break
            i += 1
    for bold in BOLD.findall(text):
        card = deck.index.find(bold)
        if card:
            found[card] = deck.index.names[card]
    return found


def check(deck: Deck, record: dict, brief: str) -> list[str]:
    """Things to look at, in plain words. Empty when nothing was found."""
    answer = record["answer"] or ""
    seen = " ".join([brief, record["question"], *(s["result"] for s in record["steps"])])
    named = cards_named(deck, answer)
    looked_up = cards_named(deck, seen)
    outside = [i for i in named if i not in deck.in_deck]
    details = deck.card_details(outside) if outside else {}
    out = []
    for i in outside:
        d = details.get(i)
        if not d or not d["legal_in_commander"]:
            out.append(f"{named[i]} is not legal in Commander.")
        elif not set(d["colour_identity"] or []) <= deck.colours:
            out.append(f"{named[i]} is outside the deck's colours.")
        if i not in looked_up and named[i] not in seen:
            out.append(f"{named[i]} was named without being looked up.")
    known = set(NUMBER.findall(seen)) | {str(n) for n in range(0, 11)}
    loose = [n for n in dict.fromkeys(NUMBER.findall(answer)) if n not in known]
    if loose:
        out.append("Figures not found in the app's data (may be the AI's own sums): " + ", ".join(loose))
    return out + shape(deck, record, named)


def shape(deck: Deck, record: dict, named: dict[str, str]) -> list[str]:
    """Where an answer leaves the shape and style that prompt.md sets."""
    answer, low, out = record["answer"] or "", (record["answer"] or "").lower(), []
    words = len(answer.split())
    if words > 220:
        out.append(f"Style: {words} words.")
    if re.search(r"\bswap|\breplace(?:s|d|ment)?\b", low):
        out.append("Style: calls changes swaps or replacements.")
    if re.search(r"^\s*(#|\d+\.\s|\|)", answer, re.M) or "](" in answer:
        out.append("Style: heading, numbered list, table or link.")
    if re.search(r"get_cards|get_deck_report|try_changes", low):
        out.append("Style: names a tool.")
    if re.search(r"\b(not|n't) (been )?(saved|changed)|saved deck is|let me know|want me to", low):
        out.append("Style: closing reminder or offer.")
    other = [b for b in BOLD.findall(answer) if not deck.index.find(b.rstrip(":"))]
    if other:
        out.append("Style: bold on something that is not a card name: " + ", ".join(other[:3]))
    tried = [s for s in record["steps"] if s["tool"] == "try_changes" and '"after"' in s["result"]]
    if tried and "cards to add" in low and "before and after:" not in low:
        out.append("Style: no before and after line.")
    looked = " ".join(s["result"] for s in record["steps"] if s["tool"] == "get_cards")
    described = [n for n in named.values() if n not in looked
                 and re.search(r"^\s*- \*\*" + re.escape(n.split(" // ")[0]) + r"\*\*:", answer, re.M)]
    if described:
        out.append("Described without looking up the card text: " + ", ".join(described))
    return out
