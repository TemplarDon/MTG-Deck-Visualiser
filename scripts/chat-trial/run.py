"""The chat trial: the app's own chat agent answers a fixed set of questions about saved decks, and the page shows the
answers, where each card came from and what it cost. First built for step 6.1 of docs/archive/mvp4-chat-plan.md; now
step 7 of docs/archive/chat-card-search-plan.md.

  python run.py --list                 saved decks (no AI)
  python run.py --deck 3 --dry-run     the questions and the size of the deck brief (no AI)
  python run.py --deck 3 [--deck 5]    the 16 questions on the chat model. PAID, stops itself at --limit

Reads the database only, and asks the code in this checkout, not the running app. Results go to data/chat-trial/,
which git ignores.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import re
import time
from datetime import datetime

import agent as trial
import checks
import data

AT_ONCE = 6
OUT = data.ROOT / "data" / "chat-trial"


OPEN_ENDED = ("Find cards", "Like a card")    # the kinds whose answers should name cards found by tag searches


def questions(deck: data.Deck) -> list[tuple[str, str]]:
    """Two for each row in "What it is for", two on theme against staples, and two about what cards do, as owners asked
    in the live chats. Card and theme names are picked from the deck by code."""
    a = deck.analysis
    theme = a.deck_themes[0].name.lower() if a.deck_themes else "main"
    spells = sorted((c for c in deck.in_deck.values() if c.group.value not in ("Land", "Commander")), key=lambda c: c.score)
    weak, middle = spells[0].name, spells[len(spells) // 2].name
    commander = next((c.name for c in deck.in_deck.values() if c.board.value == "commander"), "my commander")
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
        ("App figures", f"Why is my synergy {deck.synergy_average()}?"),
        ("App figures", f"Why is my power {a.power.score}, and what would raise it without changing the bracket?"),
        ("Like a card", f"Which other cards do what {middle} does?"),
        ("Like a card", f"What cards would work well with {commander}'s abilities?"),
    ]


async def run(decks: list[data.Deck], models: dict, budget: trial.Budget, only: int | None = None,
              repeat: int = 1, secret: str = "") -> list[dict]:
    """models: name -> provider (or a fake model in the tests). Each question runs in a thread of its own, as in the
    gateway's worker, because the agent runs its own event loop."""
    slots = asyncio.Semaphore(AT_ONCE)

    async def one(number, deck, kind, question, name, model):
        async with slots:
            record = await asyncio.to_thread(trial.ask, model, deck, question, number, secret)
        cost = trial.price(name)(record["tokens"]) if record["tokens"] and name in trial.PRICES else None
        print(f"  {name:14} {record['seconds']:5.1f}s  {record['error'] or 'answered'}  total ${budget.spent:.3f}", flush=True)
        return {**record, "deck": deck.name, "kind": kind, "model": name, "found": checks.check(record), "cost": cost}

    jobs = [one(n, deck, kind, q, name, model) for n, (deck, kind, q) in enumerate(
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
    spend = []
    for m in models:
        mine = [r for r in records if r["model"] == m]
        u, alike = checks.usage(mine), checks.repeats(mine)
        same = f"{sum(alike.values()) / len(alike):.2f} over {len(alike)} questions" if alike else "asked once"
        spend.append(f"<tr><td>{e(m)}<td>{u['tool_calls']}<td>{u['ai_calls']}<td>{u['input_tokens']:,}<td>{u['cached_tokens']:,}"
                     f"<td>{u['output_tokens']:,}<td>{same}</tr>"
                     + "".join(f"<tr><td><td colspan=6><small>{v:.2f}: {e(q)}</small></tr>" for q, v in alike.items()))
    evidence = []
    for m in models:
        mine = [r for r in records if r["model"] == m]
        ok, why = checks.passed(mine, {r["question"] for r in mine if r["kind"] in OPEN_ENDED})
        ev = checks.evidence(mine)
        evidence.append(f"<tr><td>{e(m)}<td>{'Passed' if ok else 'Not passed'}<td>{ev['with_evidence']} of {ev['outside_cards']}"
                        f"<td>{e(ev['by_source'])}<td>{ev['tag_searched']}<td>{ev['find_cards_calls']} / {ev['find_similar_calls']} / {ev['search_cards_calls']} / {ev['find_tags_calls']} / {ev['get_cards_calls']}"
                        f"<td>{ev['not_found_sent_back']} / {ev['not_found_left']}</tr>"
                        + "".join(f"<tr><td><td colspan=6 class=warn>{e(w)}</tr>" for w in why))
    body = []
    for deck, kind, question in dict.fromkeys((r["deck"], r["kind"], r["question"]) for r in records):
        cells = []
        for r in (r for r in records if (r["deck"], r["question"]) == (deck, question)):
            text = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", e(r["answer"] or "No answer. " + (r["error"] or "")))
            steps = "".join(f"<li><b>{e(s['tool'])}</b> {e(data.as_json(s['inputs']))} ({s['seconds']} s)<pre>{e(s['result'])}</pre>"
                            for s in r["steps"])
            found = "".join(f"<li>{e(c['role'])}: {e(c['name'])} <small>{e(c.get('found_by') or 'no source')}"
                            f"{' ' + e(data.as_json(c['search'])) if c.get('search') else ''}</small>" for c in r["cards"])
            cost = f"${r['cost']:.4f}" if r["cost"] is not None else "cost unknown"
            notes = "".join(f"<li>{e(f)}" for f in r["found"])
            cells.append(f"<article><h3>{e(r['model'])} <small>{r['seconds']} s, {cost}</small></h3><div class=a>{text}</div>"
                         + (f"<ul>{found}</ul>" if found else "") + (f"<ul class=warn>{notes}</ul>" if notes else "")
                         + f"<details><summary>{len(r['steps'])} tool calls</summary><ol>{steps}</ol></details></article>")
        body.append(f"<section><p class=k>{e(deck)} / {e(kind)}</p><h2>{e(question)}</h2><div class=g>{''.join(cells)}</div></section>")
    return f"""<!DOCTYPE html><html lang=en><meta charset=utf-8><title>Chat trial</title><style>
:root{{color-scheme:dark}}body{{background:#111418;color:#e6e8eb;font:16px/1.55 system-ui,sans-serif;max-width:1300px;margin:32px auto;padding:0 24px}}
h2{{font-size:20px;margin:4px 0 12px}}h3{{font-size:16px;margin:0 0 8px}}small,.k{{color:#9aa4af;font-weight:400}}.k{{margin:0}}
section{{margin:40px 0}}.g{{display:grid;grid-template-columns:1fr 1fr;gap:16px}}article{{background:#1a1f25;border-radius:8px;padding:16px;min-width:0}}
.a{{white-space:pre-wrap}}.warn{{color:#f2c26b}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:12px;color:#9aa4af;max-height:240px;overflow:auto}}
td,th{{text-align:left;padding:6px 20px 6px 0}}summary{{cursor:pointer;margin-top:12px;color:#9aa4af}}</style>
<h1>Chat trial</h1><p>Charged so far over all runs, by our count: ${budget.spent:.3f}. Yellow notes are things the code could not confirm. They are not always mistakes.</p>
<table><tr><th>Model<th>Answered<th>Average cost<th>Average time<th>Slowest<th>With notes</tr>{''.join(rows)}</table>
<h2>Per answer</h2><p>Averages per answered question. Input tokens include the cached ones. Alike: of the cards to add any repeat names, the share every repeat names (1.00 is the same cards every time).</p>
<table><tr><th>Model<th>Tool calls<th>AI calls<th>Input tokens<th>Cached<th>Output tokens<th>Alike</tr>{''.join(spend)}</table>
<h2>Where cards came from</h2><p>Passed: every question answered, no answer keeps a card no search found, and every answer to a question about what cards do names a card from a tag search.</p>
<table><tr><th>Model<th>Test<th>Outside cards with a source<th>Sources<th>From tag searches<th>find_cards / find_similar / search_cards / find_tags / get_cards calls<th>No search found: sent back / left</tr>{''.join(evidence)}</table>{''.join(body)}</html>"""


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
            print(f"{deck.name}: brief is {len(trial.brief(deck))} characters, prompt {trial.loop.PROMPT_VERSION}")
            for kind, q in questions(deck):
                print(f"  [{kind}] {q}")
        return
    budget = trial.Budget(min(args.limit, 2.0), file=OUT / "spent.txt")
    chat_model = env.get("LLM_CHAT_MODEL") or env.get("LLM_DEEP_MODEL")
    models = {m: trial.openai_provider(m, env, budget) for m in args.model or [chat_model]}
    started = time.monotonic()
    records = asyncio.run(run(decks, models, budget, args.only, args.repeat, env.get("LLM_API_KEY", "")))
    file = OUT / f"trial-{datetime.now():%Y%m%d-%H%M%S}.html"
    file.write_text(page(records, budget), encoding="utf-8")
    summary = {}
    for name in models:
        mine = [r for r in records if r["model"] == name]
        ok, _ = checks.passed(mine, {r["question"] for r in records if r["kind"] in OPEN_ENDED})
        summary[name] = {"passed": ok, **checks.usage(mine), "alike": checks.repeats(mine), "evidence": checks.evidence(mine)}
        print(f"{name}: {'passed' if ok else 'not passed'}. {checks.usage(mine)} alike {checks.repeats(mine)}")
        print(f"  {checks.evidence(mine)}")
    # The figures only, no answers or deck cards: to compare one run with another.
    file.with_suffix(".json").write_text(json.dumps({"prompt": trial.loop.PROMPT_VERSION, "repeat": args.repeat, "models": summary},
                                                    indent=1), encoding="utf-8")
    print(f"{time.monotonic() - started:.0f} s, ${budget.spent:.3f}. Read it: {file}")


if __name__ == "__main__":
    main()
