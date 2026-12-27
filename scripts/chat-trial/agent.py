"""The trial agent: one deck fixed by code, three read-only tools, hard limits and a spending guard."""

from __future__ import annotations

import asyncio
import os
import time
from dataclasses import dataclass, field
from pathlib import Path

os.environ.update(PYDANTIC_AI_NO_VERSION_CHECK="1", PYDANTIC_AI_NO_BANNER="1")

from openai import AsyncOpenAI  # noqa: E402
from pydantic_ai import Agent, RunContext, UsageLimits  # noqa: E402
from pydantic_ai.capabilities import AbstractCapability  # noqa: E402
from pydantic_ai.models.openai import OpenAIResponsesModel  # noqa: E402
from pydantic_ai.models.wrapper import WrapperModel  # noqa: E402
from pydantic_ai.providers.openai import OpenAIProvider  # noqa: E402

from data import Deck, as_json, what_if  # noqa: E402

AI_CALLS, TOOL_CALLS, TOOL_SECONDS, MESSAGE_SECONDS = 6, 10, 10, 90
RESULT_CHARS = 8000            # about 2,000 tokens
OUTPUT_TOKENS = 2500           # per AI call, thinking included
# US dollars per million tokens: new input, cached input, cache write, output (OpenAI, Dec 27, 2026).
PRICES = {"gpt-6.1-terra": (1.0, 0.05, 1.25, 5.0), "gpt-6.2-sol": (2.0, 0.10, 2.5, 10.0)}

# One prompt for every deck and conversation. Only the deck description after it changes.
INSTRUCTIONS = (Path(__file__).resolve().parent / "prompt.md").read_text(encoding="utf-8").strip()


class BudgetStop(Exception):
    """The next AI call could pass the spending limit, so it was not made."""


@dataclass
class Budget:
    """The limit covers every run together: with a file, what was spent is saved after each call and read at the start."""
    limit: float
    spent: float = 0.0
    held: float = 0.0
    file: Path | None = None

    def __post_init__(self) -> None:
        if self.file and self.file.exists():
            self.spent = float(self.file.read_text(encoding="utf-8"))

    def hold(self, amount: float) -> None:
        if self.spent + self.held + amount > self.limit:
            raise BudgetStop(f"Stopped before a call that could pass ${self.limit:.2f}.")
        self.held += amount
        self._save()

    async def hold_when_free(self, amount: float) -> None:
        """Near the limit, waits for running calls to settle, because they usually cost less than was held."""
        while self.held > 1e-9 and self.spent + self.held + amount > self.limit:
            await asyncio.sleep(0.1)
        self.hold(amount)

    def settle(self, held: float, cost: float) -> None:
        self.held -= held
        self.spent += cost
        self._save()

    def _save(self) -> None:
        """Calls still running count in full, so a crash can't lose them."""
        if self.file:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(f"{self.spent + self.held:.6f}", encoding="utf-8")


def cost_of(model: str, usage) -> float:
    new, cached, write, out = PRICES[model]
    fresh = usage.input_tokens - usage.cache_read_tokens - usage.cache_write_tokens
    return (fresh * new + usage.cache_read_tokens * cached + usage.cache_write_tokens * write
            + usage.output_tokens * out) / 1e6


class Guarded(WrapperModel):
    """Holds the most a call could cost before making it. A call that fails counts as if it cost all of that."""

    def __init__(self, wrapped, price_as: str, budget: Budget):
        super().__init__(wrapped)
        self.price_as, self.budget = price_as, budget

    async def request(self, messages, settings, params):
        _, _, write, out = PRICES[self.price_as]
        # Two characters per token is well above the real rate for English and JSON.
        size = len(repr(messages)) + len(repr(params))
        most = (size / 2 * write + OUTPUT_TOKENS * out) / 1e6
        await self.budget.hold_when_free(most)
        cost = most
        try:
            response = await super().request(messages, settings, params)
            cost = cost_of(self.price_as, response.usage)
            return response
        finally:
            self.budget.settle(most, cost)


@dataclass
class Scope:
    """Set by our code for each question. The AI never sees the deck's number."""
    deck: Deck
    steps: list[dict] = field(default_factory=list)
    calls: int = 0


class LastCallAnswers(AbstractCapability):
    """No tools on the last allowed AI call, or once the tool calls are used up, so it has to answer."""

    async def prepare_tools(self, ctx, tool_defs):
        last = ctx.usage.requests >= AI_CALLS - 1
        return [] if last or ctx.deps.calls >= TOOL_CALLS else tool_defs


async def gate(ctx: RunContext[Scope], tool: str, inputs: dict, work) -> str:
    """The only way a tool runs: counts it, times it, cuts it short and records it."""
    scope, started = ctx.deps, time.monotonic()
    scope.calls += 1
    if scope.calls > TOOL_CALLS:
        result = {"error": "limit_reached"}
    else:
        try:
            result = await asyncio.wait_for(asyncio.to_thread(work), TOOL_SECONDS)
        except what_if.ChangeError as e:
            result = {"error": "bad_input", "message": str(e)}
        except Exception as e:  # the AI is told; the message carries on
            result = {"error": "unavailable"}
            inputs = {**inputs, "failure": type(e).__name__}
    text = as_json(result)
    if len(text) > RESULT_CHARS:
        text = text[:RESULT_CHARS] + f" [cut short: {len(text) - RESULT_CHARS} more characters]"
    scope.steps.append({"tool": tool, "inputs": inputs, "result": text, "seconds": round(time.monotonic() - started, 2)})
    return text


def _resolve(deck: Deck, names: list[str]) -> tuple[list[str], list[dict]]:
    ids, missing = [], []
    for name in names:
        found = deck.index.find(name)
        if found:
            ids.append(found)
        else:
            missing.append({"name": name, "error": "not_found", "did_you_mean": deck.index.close(name)})
    return ids, missing


async def get_cards(ctx: RunContext[Scope], names: list[str]) -> str:
    """Look up 1 to 5 real cards by name: full text, cost, legality, Game Changer, approximate price, popularity rank (1 is the most played), rulings, and whether this deck may play it or already has it."""
    deck = ctx.deps.deck

    def work():
        if not 1 <= len(names) <= 5:
            return {"error": "bad_input", "message": "Give 1 to 5 names."}
        ids, missing = _resolve(deck, names)
        details = deck.card_details(ids)
        cards = [{**details[i], "fits_deck_colours": set(details[i]["colour_identity"] or []) <= deck.colours,
                  "in_deck": i in deck.in_deck} for i in dict.fromkeys(ids) if i in details]
        return {"cards": cards, "not_found": missing}
    return await gate(ctx, "get_cards", {"names": names}, work)


SECTIONS = ("bracket", "power", "synergy", "themes", "health", "mana", "combos")


async def get_deck_report(ctx: RunContext[Scope], section: str) -> str:
    """One section of the app's report on this deck, with the reasons behind the figures. section is one of: bracket, power, synergy, themes, health, mana, combos."""
    return await gate(ctx, "get_deck_report", {"section": section}, lambda: report(ctx.deps.deck, section))


def synergy_average(deck: Deck) -> int:
    """The Deck page's synergy figure: the average score of the non-land cards."""
    spells = [c for c in deck.in_deck.values() if c.group.value != "Land"]
    count = sum(c.qty for c in spells)
    return round(sum(c.score * c.qty for c in spells) / count) if count else 0


def report(deck: Deck, section: str) -> dict:
    a = deck.analysis
    name = lambda i: deck.index.names.get(i, i)  # noqa: E731
    keyword = {k.id: k.name for k in a.keywords}
    if section == "bracket":
        b = a.bracket
        return {"how": "The highest floor among the rules below sets the estimate.", "estimate": b.estimate,
                "name": b.estimate_name.value, "target": b.target, "over_by": b.over_by,
                "cards_over_target": [name(i) for i in b.cards_to_cut],
                "rules": [{"rule": r.name, "value": r.value, "status": r.status.value, "lowest_bracket": r.floor,
                           "detail": r.detail, "cards": [name(i) for i in r.oracle_ids]} for r in b.rules],
                "cannot_tell": b.unknowns}
    if section == "power":
        p = a.power
        return {"how": "A weighted average of the parts, kept inside the range for the deck's bracket.", "score": p.score,
                "before_range": p.raw_score, "range": [p.band.min, p.band.max],
                "parts": [{"part": s.name, "score": s.value, "weight": s.weight, "driven_by": [name(i) for i in s.drivers]}
                          for s in p.subscores]}
    if section == "synergy":
        spells = sorted((c for c in deck.in_deck.values() if c.group.value != "Land"), key=lambda c: -c.score)
        show = lambda cs: [{"card": c.name, "score": c.score, "linked_cards": c.links} for c in cs]  # noqa: E731
        return {"how": "Each non-land card is scored on its 5 strongest partners, against the best card in the deck "
                       "(100). The deck's figure is the average, so weakly linked cards pull it down.",
                "deck_average": synergy_average(deck), "highest": show(spells[:12]), "lowest": show(spells[-15:]),
                "no_links": sum(1 for c in spells if not c.links)}
    if section == "themes":
        return {"how": "Percentages show how the deck's theme cards divide.",
                "themes": [{"theme": t.name, "percent": t.percent, "cards": t.card_count} for t in a.deck_themes or []],
                "mechanics": [{"mechanic": keyword.get(k.keyword, k.keyword), "enablers": k.enabler_count,
                               "payoffs": k.payoff_count, "cards": [name(i) for i in k.oracle_ids][:20]}
                              for k in sorted(a.keyword_map.keywords, key=lambda k: -k.count)[:10]]}
    if section == "health":
        return {"checks": [{"check": h.label, "status": h.status.value, "message": h.message,
                            "cards": [name(i) for i in h.oracle_ids][:25]} for h in a.health]}
    if section == "mana":
        s = a.stats
        return {"cards": s.total_cards, "lands": s.lands, "average_mana_value": s.avg_mana_value,
                "curve": {("7+" if c.mv == 7 else str(c.mv)): c.count for c in s.curve}, "coloured_symbols": s.pips.model_dump()}
    if section == "combos":
        return {"combos": [{"cards": [name(i) for i in c.oracle_ids], "makes": c.produces, "mana": c.mana_needed,
                            "steps": (c.description or "")[:400]} for c in a.bracket.combos[:10]],
                "total": len(a.bracket.combos)}
    return {"error": "bad_input", "message": "Sections: " + ", ".join(SECTIONS)}


async def try_changes(ctx: RunContext[Scope], add: list[str], cut: list[str]) -> str:
    """Bracket, power, synergy, health and themes of this deck before and after adding and cutting cards, by name. Changes nothing in the saved deck."""
    deck = ctx.deps.deck

    def work():
        if not add and not cut or len(add) + len(cut) > 20:
            return {"error": "bad_input", "message": "Give 1 to 20 cards."}
        add_ids, bad_add = _resolve(deck, add)
        cut_ids, bad_cut = _resolve(deck, cut)
        if bad_add or bad_cut:
            return {"error": "not_found", "not_found": bad_add + bad_cut}
        details = deck.card_details(add_ids)
        off = [d["name"] for d in details.values()
               if not d["legal_in_commander"] or not set(d["colour_identity"] or []) <= deck.colours]
        if off:
            return {"error": "bad_input", "message": "Not legal in this deck: " + ", ".join(off)}
        result = deck.compare(add_ids, cut_ids)
        return {"game_changers_added": [d["name"] for d in details.values() if d["game_changer"]],
                **{side: _measures(getattr(result, side)) for side in ("before", "after")}}
    return await gate(ctx, "try_changes", {"add": add, "cut": cut}, work)


def _measures(m) -> dict:
    return {**m.model_dump(mode="json", exclude={"health", "deck_themes"}),
            "health_problems": [h.message for h in m.health if h.status.value != "pass"],
            "themes": {t.name: t.percent for t in m.deck_themes[:5]}}


def brief(deck: Deck) -> str:
    """What the AI is told about the deck: names, costs and types, and the app's main figures."""
    a = deck.analysis
    lines = [f"- {c.qty}x {c.name} | {c.mana_cost or 'no cost'} | {c.type_line}"
             for c in sorted(deck.in_deck.values(), key=lambda c: (c.group.value, c.name)) if c.board.value != "commander"]
    problems = "; ".join(h.message for h in a.health if h.status.value != "pass") or "none"
    return "\n".join([
        f"Deck name: {deck.name}",
        "Commander: " + ", ".join(c.name for c in deck.in_deck.values() if c.board.value == "commander"),
        f"Colours: {''.join(a.stats.color_identity) or 'colourless'}. Cards: {a.stats.total_cards}, lands: {a.stats.lands}, "
        f"average mana value: {a.stats.avg_mana_value}.",
        f"Bracket estimate: {a.bracket.estimate}, target: {a.bracket.target or 'not set'}. Power: {a.power.score}. "
        f"Synergy: {synergy_average(deck)}.",
        "Themes: " + ", ".join(f"{t.name} {t.percent}%" for t in (a.deck_themes or [])[:6]),
        f"Health problems: {problems}",
        "Cards:", *lines])


def openai_model(name: str, env: dict[str, str], budget: Budget) -> Guarded:
    client = AsyncOpenAI(base_url=env["LLM_BASE_URL"].rstrip("/"), api_key=env["LLM_API_KEY"], max_retries=0, timeout=80)
    settings = {"openai_store": False, "max_tokens": OUTPUT_TOKENS}
    if env.get("LLM_REASONING_EFFORT"):
        settings["openai_reasoning_effort"] = env["LLM_REASONING_EFFORT"]
    return Guarded(OpenAIResponsesModel(name, provider=OpenAIProvider(openai_client=client), settings=settings), name, budget)


agent = Agent(deps_type=Scope, tools=[get_cards, get_deck_report, try_changes], capabilities=[LastCallAnswers()], retries=1)


@agent.instructions
def _instructions(ctx: RunContext[Scope]) -> str:
    return INSTRUCTIONS + "\n\n# The deck\n" + brief(ctx.deps.deck)


async def ask(model, deck: Deck, question: str) -> dict:
    """One question from start to finish. Always returns a record, also when it fails."""
    scope, started, out = Scope(deck), time.monotonic(), {"question": question, "answer": None, "error": None, "usage": None}
    try:
        async with asyncio.timeout(MESSAGE_SECONDS):
            result = await agent.run(question, model=model, deps=scope, usage_limits=UsageLimits(request_limit=AI_CALLS))
        out["answer"], out["usage"] = result.output, result.usage
    except TimeoutError:
        out["error"] = f"No answer within {MESSAGE_SECONDS} seconds."
    except BudgetStop as e:
        out["error"] = str(e)
    except Exception as e:  # provider errors can quote the request, so keep only a short part
        out["error"] = f"{type(e).__name__}: {str(e)[:300]}"
    return {**out, "steps": scope.steps, "seconds": round(time.monotonic() - started, 1)}
