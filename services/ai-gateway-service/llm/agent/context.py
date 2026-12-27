"""What the AI is told before it starts: the deck in brief, the conversation so far, and the owner's trial list."""

from __future__ import annotations

from dataclasses import dataclass, field

from llm.agent import deck_change
from llm.agent.answer import cards_line
from llm.agent.gate import Run
from llm.agent.memory import Memory
from llm.agent.tools.common import health_checks, open_slots
from llm.agent.tools.deck import synergy_average


@dataclass(frozen=True)
class Turn:
    """A finished question and its answer."""

    question: str
    text: str
    cards: list[dict] = field(default_factory=list)     # name and role of each card in the answer
    deck_changes: list[dict] = field(default_factory=list)     # what changed in the deck just before the question


def brief(run: Run) -> str:
    """The deck: names, costs and types, and the app's main figures. No card texts and no numbers that identify it."""
    a = run.analysis
    total = a.stats.total_cards
    commanders = [run.in_deck[i].name for i in run.commanders]
    slots = open_slots(total)
    lines = [f"- {c.qty}x {c.name} | {c.mana_cost or 'no cost'} | {c.type_line}"
             for c in sorted(run.in_deck.values(), key=lambda c: (c.group.value, c.name)) if c.oracle_id not in run.commanders]
    problems = "; ".join(h.message for h in health_checks(a.health, total) if h.status.value != "pass") or "none"
    colours = "not known yet" if run.colours is None else "".join(a.stats.color_identity) or "colourless"
    return "\n".join([
        f"Deck name: {run.scope.deck_name}",
        f"Commander: {', '.join(commanders) or 'none chosen yet'}",
        f"This deck is unfinished: {slots} slots are open." if slots else "This deck is full: no open slots.",
        f"Colours: {colours}. Cards: {total}, lands: {a.stats.lands}, average mana value: {a.stats.avg_mana_value}.",
        f"Bracket estimate: {a.bracket.estimate}, target: {run.scope.intent.target_bracket or 'not set'}. "
        f"Power: {a.power.score}. Synergy: {synergy_average(run)}.",
        "Themes: " + (", ".join(f"{t.name} {t.percent}%" for t in (a.deck_themes or [])[:6]) or "none yet"),
        f"{'Still short of the targets for a full deck' if slots else 'Health problems'}: {problems}",
        "Cards:", *lines])


def _asked(changes: list[dict], text: str) -> str:
    return "\n\n".join([*(f"[{deck_change.describe(c)}]" for c in changes), text])


def question(run: Run, text: str) -> str:
    """The question, after a note on how the deck changed and the owner's trial list, if there are any."""
    names = run.index.names
    parts = [f"{words}: {', '.join(names.get(i, 'unknown card') for i in ids)}." for words, ids in
             (("Cards to add", run.scope.trial_add), ("Cards to cut", run.scope.trial_cut)) if ids]
    if parts:
        text = f"[The owner's trial list, not saved in the deck. {' '.join(parts)}]\n\n{text}"
    return _asked(run.deck_changes, text)


def history(turns: list[Turn], memory: Memory | None = None) -> list[tuple[str, str]]:
    """(question, answer) pairs as the AI sees them, oldest first. The notes on older turns go before the first."""
    out = [(_asked(t.deck_changes, t.question), "\n\n".join(p for p in (t.text, cards_line(t.cards)) if p)) for t in turns]
    if memory and out:
        out[0] = (f"[Your notes on the earlier part of this conversation.\n{memory.as_text()}]\n\n{out[0][0]}", out[0][1])
    return out
