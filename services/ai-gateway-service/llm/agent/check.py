"""What code checks about an answer: are its cards real, looked up, found by a search, and possible in their role?

correction() runs while the AI can still fix something. finish() runs on the final answer, adds the card data the page
needs, marks what is still wrong, and notes figures and style for us. An answer is never thrown away here.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from llm.agent.answer import Answer, AnswerCard
from llm.agent.gate import Evidence, Run, shorten
from llm.agent.tools import TOOLS
from llm.agent.tools.common import open_slots

MOST_WORDS = 220             # the prompt asks for 200
RESULT_PREFIX = "The app checked your answer. Correct it if this changes it, then give the whole answer again."

_WORD = re.compile(r"[\w'\u2019\-,]+|//")
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
_SMALL = {"a", "an", "and", "at", "by", "for", "from", "in", "into", "of", "on", "or", "the", "to", "with", "//"}

PROBLEMS = {
    "unknown": "no card has this name",
    "not_legal": "it is not legal in Commander",
    "off_colour": "it is outside the deck's colours",
    "in_deck": "it is already in the deck, so it can't be added",
    "not_in_deck": "it is not in the deck, so it can't be cut or kept",
    "commander": "it is the commander, so it can't be cut",
    "not_found": "no search found this card. Find it with search_cards or get_suggestions, or leave it out",
}


@dataclass
class _Checked:
    card: AnswerCard
    oracle_id: str | None
    problem: str | None = None      # a key of PROBLEMS


def names_in_text(run: Run, text: str) -> list[str]:
    """oracle_ids of cards named in the text, in order. Only names of two or more words written with capitals:
    single words such as "Opt" or "Fear" are too often just words."""
    found: list[str] = []
    for line in text.splitlines():
        words = [(m.start(), m.end()) for m in _WORD.finditer(line)]
        i = 0
        while i < len(words):
            for n in range(min(8, len(words) - i), 1, -1):
                chunk = re.sub(r"['\u2019]s$", "", line[words[i][0]:words[i + n - 1][1]].rstrip(","))
                if not chunk[0].isupper() or not all(w[0].isupper() or w.lower() in _SMALL or not w[0].isalpha() for w in chunk.split()):
                    continue
                if card := run.index.find(chunk):
                    found.append(card)
                    i += n - 1
                    break
            i += 1
    return list(dict.fromkeys(found))


def note_given(run: Run, question: str, turns: list) -> None:
    """Cards the AI may use without a search: those the owner named or put on the trial list, and those earlier answers
    in this chat had found. Deck cards need nothing: run.in_deck holds them."""
    for oracle_id in [*run.scope.trial_add, *run.scope.trial_cut, *names_in_text(run, question)]:
        run.note_found(oracle_id, Evidence("question"))
    for turn in turns:
        for card in turn.cards:
            if card.get("oracle_id") and card.get("found_by"):
                run.note_found(card["oracle_id"], Evidence("earlier_answer"))


def _judge(run: Run, answer: Answer) -> list[_Checked]:
    """Every card once: those in `cards`, then any that is only named in the text, as a mention."""
    out: list[_Checked] = []
    seen: set[str] = set()
    for card in answer.cards:
        oracle_id = run.index.find(card.name)
        key = oracle_id or card.name.lower()
        if key not in seen:
            seen.add(key)
            out.append(_Checked(card, oracle_id))
    for oracle_id in names_in_text(run, answer.text):
        if oracle_id not in seen:
            seen.add(oracle_id)
            out.append(_Checked(AnswerCard(name=run.index.names[oracle_id], role="mention", reason=None), oracle_id))
    details = run.cards.details(c.oracle_id for c in out if c.oracle_id)
    for c in out:
        d = details.get(c.oracle_id or "")
        here = c.oracle_id in run.in_deck
        if d is None:
            c.problem = "unknown"
        elif c.card.role == "add":
            c.problem = ("in_deck" if here else "not_legal" if not d["legal_in_commander"]
                         else "off_colour" if run.fits_colours(d["colour_identity"]) is False else None)
        elif c.card.role in ("cut", "keep"):
            c.problem = ("not_in_deck" if not here
                         else "commander" if c.card.role == "cut" and c.oracle_id in run.commanders else None)
        if c.problem is None and d is not None and not here and c.oracle_id not in run.found:
            c.problem = "not_found"     # an add or a mention from outside the deck that no tool gave
    return out


def _backed(run: Run, oracle_id: str) -> bool:
    return oracle_id in run.in_deck or oracle_id in run.found


def _unread(run: Run, c: _Checked) -> bool:
    """The AI says something about the card, or names one from outside the deck, without having been given its text."""
    return (c.oracle_id is not None and c.oracle_id not in run.texts_given
            and (c.card.reason is not None or c.oracle_id not in run.in_deck))


def correction(run: Run, answer: Answer) -> str | None:
    """What to send back to the AI, with any missing card texts. None when the answer can stand."""
    cards = _judge(run, answer)
    problems = [{"card": c.card.name, "problem": PROBLEMS[c.problem],
                 **({"did_you_mean": run.index.close(c.card.name)} if c.problem == "unknown" else {})}
                for c in cards if c.problem]
    run.sent_back.update(c.oracle_id for c in cards if c.problem == "not_found")
    # Texts only for cards the AI may use: sending the text of a card it recalled is what let such cards through.
    unread = [c.oracle_id for c in cards if _unread(run, c) and _backed(run, c.oracle_id)]
    if not problems and not unread:
        return None
    details = run.cards.details(unread)
    data: dict = {}
    if problems:
        data["problems"] = problems
    if details:
        data["cards_you_had_not_read"] = "Their texts are under cards."
        data["cards"] = list(details.values())
    text = shorten(data, run.limits.result_characters)
    run.give(text, {i: d["name"] for i, d in details.items()})
    return f"{RESULT_PREFIX}\n{text}"


def finish(run: Run, answer: Answer) -> tuple[list[dict], list[dict], dict | None]:
    """(cards with their data for the page, notes for us, the last tried changes)."""
    judged = _judge(run, answer)
    ids = [c.oracle_id for c in judged if c.oracle_id]
    details, pictures = run.cards.details(ids), run.cards.pictures(ids)
    cards = []
    for c in judged:
        d = details.get(c.oracle_id or "", {})
        cards.append({
            "name": d.get("name", c.card.name), "role": c.card.role, "reason": c.card.reason, "oracle_id": c.oracle_id,
            "image_uris": pictures.get(c.oracle_id or ""), "in_deck": c.oracle_id in run.in_deck,
            "legal": d.get("legal_in_commander"), "fits_colours": run.fits_colours(d["colour_identity"]) if d else None,
            "game_changer": d.get("game_changer", False), "checked": bool(d) and not _unread(run, c), "problem": c.problem,
            **_found_by(run, c.oracle_id)})
    changes = run.changes
    if changes:
        roles = {role: {c["oracle_id"] for c in cards if c["role"] == role} for role in ("add", "cut")}
        same = all(roles[side] == {c["oracle_id"] for c in changes[side]} for side in ("add", "cut"))
        changes = {**changes, "matches_answer": same}
    return cards, _notes(run, answer, cards), changes


def _found_by(run: Run, oracle_id: str | None) -> dict:
    if oracle_id is None:
        return {}
    if oracle_id in run.in_deck:
        return {"found_by": "deck"}
    evidence = run.found.get(oracle_id)
    if evidence is None:
        return {}
    return {"found_by": evidence.source, **({"search": evidence.inputs} if evidence.source == "search" else {})}


def _notes(run: Run, answer: Answer, cards: list[dict]) -> list[dict]:
    """For judging the prompt, not for the page: some of these are harmless."""
    words = " ".join([answer.text, *(c.reason or "" for c in answer.cards)])
    low, style = words.lower(), []
    count = len(words.split())
    if count > MOST_WORDS:
        style.append(f"{count} words")
    if re.search(r"\bswap|\breplace(?:s|d|ment|ments)?\b", low):
        style.append("calls changes swaps or replacements")
    if re.search(r"^\s*(#|\d+\.\s|\|)", answer.text, re.M) or "](" in words or "**" in words:
        style.append("heading, numbered list, table, link or bold")
    if any(t.name in low for t in TOOLS):
        style.append("names a tool")
    if re.search(r"let me know|want me to|(not|n't) (been )?saved", low):
        style.append("closing offer or reminder")
    if any(c.role != "mention" and not c.reason for c in answer.cards):
        style.append("a recommended card has no reason")
    adds, cuts = (sum(c["role"] == role for c in cards) for role in ("add", "cut"))
    slots = open_slots(run.analysis.stats.total_cards)
    if slots and adds > slots + cuts:
        style.append("more cards to add than open slots")
    if run.changes and adds + cuts and "before and after:" not in low:
        style.append("no before and after line")
    known = set(_NUMBER.findall(" ".join(run.given))) | {str(n) for n in range(11)}
    figures = [n for n in dict.fromkeys(_NUMBER.findall(words)) if n not in known]
    unsupported = sum(c["problem"] == "not_found" for c in cards)
    dropped = len(run.sent_back - {c["oracle_id"] for c in cards})
    evidence = [text for n, text in ((dropped, f"{dropped} cards no search found were left out"),
                                     (unsupported, f"{unsupported} cards no search found stayed")) if n]
    return ([{"kind": "style", "text": s} for s in style] + [{"kind": "figure", "text": n} for n in figures]
            + [{"kind": "evidence", "text": e} for e in evidence])
