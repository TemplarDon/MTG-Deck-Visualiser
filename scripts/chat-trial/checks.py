"""What the trial reports about an answer. The app's own checks (llm/agent/check.py) have already run: this only puts
their results in words, counts where the cards came from (docs/archive/chat-card-search-plan.md, step 7), and measures
what the answers cost and how alike repeats are (docs/archive/chat-workflow-tools-plan.md, step 9)."""

from __future__ import annotations

from collections import Counter

PROBLEMS = {
    "unknown": "is not a real card", "not_legal": "is not legal in Commander", "off_colour": "is outside the deck's colours",
    "in_deck": "is already in the deck", "not_in_deck": "is not in the deck", "commander": "is the commander",
    "not_found": "came from no search",
}


def outside(record: dict) -> list[dict]:
    """The real cards of the answer that are not in the deck."""
    return [c for c in record["cards"] if c.get("oracle_id") and not c["in_deck"]]


def tag_searched(card: dict) -> bool:
    """Found by a search on oracle tags: search_cards or find_cards with tags, or find_similar, which compares tags."""
    search = card.get("search") or {}
    return card.get("found_by") == "search" and bool(search.get("oracle_tags") or search.get("like_card"))


def check(record: dict) -> list[str]:
    """Things to look at, in plain words. Empty when nothing was found."""
    out = [f"{c['name']} ({c['role']}) {PROBLEMS.get(c['problem'], c['problem'])}." for c in record["cards"] if c["problem"]]
    out += [f"{c['name']} was described without its text being read." for c in record["cards"]
            if not c["problem"] and not c["checked"]]
    words = {"style": "Style", "figure": "Figure not in the app's data (may be the AI's own sum)", "evidence": "Evidence"}
    return out + [f"{words.get(n['kind'], n['kind'])}: {n['text']}" for n in record["notes"]]


def evidence(records: list[dict]) -> dict:
    """Over the answered questions: where outside cards came from, the lookups made, and cards no search found."""
    done = [r for r in records if r["answer"] is not None]
    cards = [c for r in done for c in outside(r)]
    calls = Counter(s["tool"] for r in done for s in r["steps"])
    return {
        "answers": len(done),
        "outside_cards": len(cards),
        "with_evidence": sum(bool(c.get("found_by")) for c in cards),
        "by_source": dict(Counter(c.get("found_by") or "none" for c in cards).most_common()),
        "tag_searched": sum(tag_searched(c) for c in cards),
        "find_cards_calls": calls["find_cards"],
        "find_similar_calls": calls["find_similar"],
        "search_cards_calls": calls["search_cards"],
        "find_tags_calls": calls["find_tags"],
        "get_cards_calls": calls["get_cards"],
        "not_found_sent_back": sum(len(r["sent_back"]) for r in done),
        "not_found_left": sum(c["problem"] == "not_found" for c in cards),
        "answers_with_not_found": sum(any(c["problem"] == "not_found" for c in outside(r)) for r in done),
    }


def usage(records: list[dict]) -> dict:
    """Averages per answered question: tool calls, AI calls and tokens (input includes cached)."""
    done = [r for r in records if r["answer"] is not None]
    n = len(done) or 1
    tokens = [t for r in done for t in r["tokens"]]
    return {
        "answers": len(done),
        "tool_calls": round(sum(len(r["steps"]) for r in done) / n, 1),
        "ai_calls": round(len(tokens) / n, 1),
        "input_tokens": round(sum(t.input for t in tokens) / n),
        "cached_tokens": round(sum(t.cached for t in tokens) / n),
        "output_tokens": round(sum(t.output for t in tokens) / n),
    }


def repeats(records: list[dict]) -> dict[str, float]:
    """For each question asked more than once: the cards to add that every answer names, out of all the cards to add
    any of them names. 1.0 when they all name the same cards, or none. Unanswered repeats are left out."""
    asked: dict[str, list[set[str]]] = {}
    for r in records:
        if r["answer"] is not None:
            asked.setdefault(r["question"], []).append({c["name"] for c in r["cards"] if c["role"] == "add"})
    out = {}
    for question, answers in asked.items():
        if len(answers) > 1:
            every, any_ = set.intersection(*answers), set.union(*answers)
            out[question] = round(len(every) / len(any_), 2) if any_ else 1.0
    return out


def passed(records: list[dict], open_ended: set[str]) -> tuple[bool, list[str]]:
    """The plan's test: every question is answered, no final answer keeps a card no search found, and the open-ended
    questions name cards that tag searches found. `open_ended` are those questions."""
    done = [r for r in records if r["answer"] is not None]
    why = [f"No answer: {r['question']}" for r in records if r["answer"] is None]
    why += [f"Kept a card no search found: {r['question']}" for r in done
           if any(c["problem"] == "not_found" for c in outside(r))]
    why += [f"No card from a tag search: {r['question']}" for r in done
            if r["question"] in open_ended and not any(tag_searched(c) for c in outside(r))]
    return not why and bool(done), why
