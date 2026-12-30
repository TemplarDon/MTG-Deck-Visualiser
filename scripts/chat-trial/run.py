"""Step 6.1 of docs/archive/mvp4-chat-plan.md: does the chat's AI work, is it any good, and what does it cost?

  python run.py --list                 saved decks (no AI)
  python run.py --deck 3 --dry-run     the questions and the size of the deck brief (no AI)
  python run.py --deck 3 [--deck 5]    the 14 questions on both models. PAID, stops itself at --limit

Reads the database only. Results go to data/chat-trial/, which git ignores.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import re
import time
from datetime import datetime

import agent as trial
import checks
import data

AT_ONCE = 6
OUT = data.ROOT / "data" / "chat-trial"


def questions(deck: data.Deck) -> list[tuple[str, str]]:
    """Two for each row in "What it is for", and two on theme against staples. Card and theme names are picked from the deck by code."""
    a = deck.analysis
    theme = a.deck_themes[0].name.lower() if a.deck_themes else "main"
    spells = sorted((c for c in deck.in_deck.values() if c.group.value not in ("Land", "Commander")), key=lambda c: c.score)
    weak, middle = spells[0].name, spells[len(spells) // 2].name
    colour = {"W": "white", "U": "blue", "B": "black", "R": "red", "G": "green"}.get((a.stats.color_identity or ["C"])[0], "colourless")
    # Down one bracket, or up one for a deck that is already low.
    goal = a.bracket.estimate - 1 if a.bracket.estimate > 2 else a.bracket.estimate + 1
    return [
        ("Bracket", f"Get this to Bracket {goal} without losing the {theme} theme."),
        ("Bracket", "Which cards put this deck in its bracket, and which would you keep?"),
        ("Short of", "What is this deck short of?"),
        ("Short of", "If I could fix only one weakness, which one, and with which cards?"),
        ("Worth a slot", f"Is {weak} worth a slot?"),
        ("Worth a slot", f"Is {middle} worth a slot, and what happens if I cut it?"),
        ("How it wins", "How does this deck win, and what stops it?"),
        ("How it wins", "What should my first four turns look like?"),
        ("Find cards", f"Which {colour} cards would give this deck more card draw?"),
        ("Find cards", f"Name three cards that support the {theme} theme and aren't in the list."),
        ("Theme and staples", "Which staples am I missing?"),
        ("Theme and staples", "Which cards are off-theme but still worth keeping?"),
        ("App figures", f"Why is my synergy {trial.synergy_average(deck)}?"),
        ("App figures", f"Why is my power {a.power.score}, and what would raise it without changing the bracket?"),
    ]


async def run(decks: list[data.Deck], models: dict, budget: trial.Budget, only: int | None = None,
              repeat: int = 1) -> list[dict]:
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(deck, kind, question, name, model):
        async with slots:
            record = await trial.ask(model, deck, question)
        found = await asyncio.to_thread(checks.check, deck, record, trial.brief(deck)) if record["answer"] else []
        cost = trial.cost_of(name, record["usage"]) if record["usage"] else None
        print(f"  {name:14} {record['seconds']:5.1f}s  {record['error'] or 'answered'}  total ${budget.spent:.3f}", flush=True)
        return {**record, "deck": deck.name, "kind": kind, "model": name, "found": found, "cost": cost}

    jobs = [one(deck, kind, q, name, model) for n, (deck, kind, q) in enumerate(
                (d, k, q) for d in decks for k, q in questions(d)) if only is None or n < only
            for name, model in models.items() for _ in range(repeat)]
    return await asyncio.gather(*jobs)


def page(records: list[dict], budget: trial.Budget) -> str:
    """The answers side by side, for reading."""
    e = lambda s: html.escape(str(s))  # noqa: E731
    models = list(dict.fromkeys(r["model"] for r in records))
    rows = []
    for m in models:
        mine = [r for r in records if r["model"] == m]
        done = [r for r in mine if r["answer"]]
        n = len(done) or 1
        rows.append(f"<tr><td>{e(m)}<td>{len(done)} of {len(mine)}<td>${sum(r['cost'] or 0 for r in done) / n:.4f}"
                    f"<td>{sum(r['seconds'] for r in done) / n:.0f} s<td>{max((r['seconds'] for r in done), default=0):.0f} s"
                    f"<td>{sum(bool(r['found']) for r in done)}</tr>")
    body = []
    for deck, kind, question in dict.fromkeys((r["deck"], r["kind"], r["question"]) for r in records):
        cells = []
        for r in (r for r in records if (r["deck"], r["question"]) == (deck, question)):
            text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(r["answer"] or "No answer. " + (r["error"] or "")))
            steps = "".join(f"<li><b>{e(s['tool'])}</b> {e(data.as_json(s['inputs']))} ({s['seconds']} s)<pre>{e(s['result'])}</pre>"
                            for s in r["steps"])
            cost = f"${r['cost']:.4f}" if r["cost"] is not None else "cost unknown"
            notes = "".join(f"<li>{e(f)}" for f in r["found"])
            cells.append(f"<article><h3>{e(r['model'])} <small>{r['seconds']} s, {cost}</small></h3><div class=a>{text}</div>"
                         + (f"<ul class=warn>{notes}</ul>" if notes else "")
                         + f"<details><summary>{len(r['steps'])} tool calls</summary><ol>{steps}</ol></details></article>")
        body.append(f"<section><p class=k>{e(deck)} / {e(kind)}</p><h2>{e(question)}</h2><div class=g>{''.join(cells)}</div></section>")
    return f"""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Chat trial</title><style>
:root{{color-scheme:dark}}body{{background:#111418;color:#e6e8eb;font:16px/1.55 system-ui,sans-serif;max-width:1300px;margin:32px auto;padding:0 24px}}
h2{{font-size:20px;margin:4px 0 12px}}h3{{font-size:16px;margin:0 0 8px}}small,.k{{color:#9aa4af;font-weight:400}}.k{{margin:0}}
section{{margin:40px 0}}.g{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}article{{background:#1a1f25;border-radius:8px;padding:16px;min-width:0}}
.a{{white-space:pre-wrap}}.warn{{color:#f2c26b}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;color:#9aa4af;max-height:240px;overflow:auto}}
td,th{{text-align:left;padding:6px 20px 6px 0}}summary{{cursor:pointer;margin-top:12px;color:#9aa4af}}</style>
<h1>Chat trial</h1><p>Charged so far over all runs, by our count: ${budget.spent:.3f}. Yellow notes are things the code could not confirm. They are not always mistakes.</p>
<table><tr><th>Model<th>Answered<th>Average cost<th>Average time<th>Slowest<th>With notes</tr>{''.join(rows)}</table>{''.join(body)}</html>"""


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--list", action="store_true")
    p.add_argument("--deck", type=int, action="append", default=[])
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--only", type=int, help="only the first N questions")
    p.add_argument("--model", action="append", help="only this model; can be given twice")
    p.add_argument("--repeat", type=int, default=1, help="ask each question this many times, to compare")
    p.add_argument("--limit", type=float, default=2.0, help="US dollars for all runs together, at most 2")
    args = p.parse_args()
    env = data.read_env()
    if args.list or not args.deck:
        for d in data.list_decks(env):
            print(d[0], d[1])
        return
    decks = [data.load_deck(env, i) for i in args.deck]
    if args.dry_run:
        for deck in decks:
            print(f"{deck.name}: brief is {len(trial.brief(deck))} characters")
            for kind, q in questions(deck):
                print(f"  [{kind}] {q}")
        return
    budget = trial.Budget(min(args.limit, 2.0), file=OUT / "spent.txt")
    models = {m: trial.openai_model(m, env, budget) 
              for m in args.model or (env["LLM_SUMMARY_MODEL"], env["LLM_DEEP_MODEL"])}
    started = time.monotonic()
    records = asyncio.run(run(decks, models, budget, args.only, args.repeat))
    file = OUT / f"trial-{datetime.now():%Y%m%d-%H%M%S}.html"
    file.write_text(page(records, budget), encoding="utf-8")
    print(f"{time.monotonic() - started:.0f} s, ${budget.spent:.3f}. Read it: {file}")


if __name__ == "__main__":
    main()
