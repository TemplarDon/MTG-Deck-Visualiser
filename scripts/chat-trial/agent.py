"""The trial asks the gateway's own chat agent (llm.agent.loop): the same prompt, tools, gate and answer checks as the
app. Only three things differ: the deck analysis runs in this process instead of through deck-analysis-service, no
conversation history is kept, and a spending guard holds what each AI call could cost before it is made.
"""

from __future__ import annotations

import asyncio
import threading
import time
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import data  # noqa: F401  (puts the app's packages on the path)
from analysis import oracle_tags, search, service, suggest, what_if
from analysis.cards import UnknownCardError
from llm.agent import catalogue, check, gate, limits, loop
from llm.agent.analysis_client import Refused
from llm.agent.cards import CardData
from llm.agent.scope import Scope
from mtg_common.analysis_models import CardSearchRequest, WhatIfRequest
from pydantic_ai.models.wrapper import WrapperModel

# US dollars per million tokens: new input, cached input, output (OpenAI, Dec 27, 2026).
PRICES = {"gpt-6.1-terra": (1.0, 0.05, 5.0), "gpt-6.2-sol": (2.0, 0.10, 10.0)}
LIMITS = limits.load()
CATALOGUE = catalogue.load()


class BudgetStop(Exception):
    """The next AI call could pass the spending limit, so it was not made."""


@dataclass
class Budget:
    """The limit covers every run together: with a file, what was spent is saved after each call and read at the start.
    Questions run in threads of their own, so every change is made under a lock."""
    limit: float
    spent: float = 0.0
    held: float = 0.0
    file: Path | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def __post_init__(self) -> None:
        if self.file and self.file.exists():
            self.spent = float(self.file.read_text(encoding="utf-8"))

    def hold(self, amount: float) -> None:
        with self._lock:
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
        with self._lock:
            self.held -= held
            self.spent += cost
            self._save()

    def _save(self) -> None:
        """Calls still running count in full, so a crash can't lose them."""
        if self.file:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            self.file.write_text(f"{self.spent + self.held:.6f}", encoding="utf-8")


def cost_of(model: str, tokens: loop.Tokens) -> float:
    new, cached, out = PRICES[model]
    return ((tokens.input - tokens.cached) * new + tokens.cached * cached + tokens.output * out) / 1e6


class Guarded(WrapperModel):
    """Holds the most a call could cost before making it. A call that fails counts as if it cost all of that."""

    def __init__(self, wrapped, price_as: str, budget: Budget):
        super().__init__(wrapped)
        self.price_as, self.budget = price_as, budget

    async def request(self, messages, settings, params):
        new, _, out = PRICES[self.price_as]
        # Two characters per token is well above the real rate for English and JSON.
        size = len(repr(messages)) + len(repr(params))
        most = (size / 2 * new + LIMITS.output_tokens * out) / 1e6
        await self.budget.hold_when_free(most)
        cost = most
        try:
            response = await super().request(messages, settings, params)
            u = response.usage
            cost = cost_of(self.price_as, loop.Tokens(u.input_tokens, u.cache_read_tokens, u.output_tokens))
            return response
        finally:
            self.budget.settle(most, cost)


@dataclass(frozen=True)
class GuardedProvider(loop.Provider):
    """The app's provider, with the spending guard around the model it opens for each message."""
    budget: Budget | None = field(default=None, compare=False, hash=False)

    @asynccontextmanager
    async def open(self, seconds: float, output_tokens: int):
        async with super().open(seconds, output_tokens) as model:
            yield Guarded(model, self.model, self.budget)


def openai_provider(name: str, env: dict[str, str], budget: Budget) -> GuardedProvider:
    if name not in PRICES:
        raise SystemExit(f"No price for {name}. Add it to PRICES in agent.py first.")
    return GuardedProvider(env["LLM_BASE_URL"].rstrip("/"), env["LLM_API_KEY"], name, env.get("LLM_REASONING_EFFORT") or None,
                           budget=budget)


class LocalAnalysis:
    """What the gateway's AnalysisClient asks deck-analysis-service, answered by the same code in this process."""

    def __init__(self, deck: data.Deck):
        self.deck = deck

    def analysis(self):
        return self.deck.analysis

    def _combos(self):
        return service.matched_combos(self.deck.conn, [c.oracle_id for c in self.deck.analysis.cards if c.board.value != "maybe"])

    def suggestions(self):
        d = self.deck
        with d.lock:
            return suggest.engine_suggestions(d.conn, d.analysis, self._combos(), d.rules, d.intent.target_bracket,
                                              d.settings.extra_turn_threshold)

    def search(self, filters: dict[str, Any]):
        d = self.deck
        request = CardSearchRequest(**filters, target_bracket=d.intent.target_bracket,
                                    extra_turn_threshold=d.settings.extra_turn_threshold)
        with d.lock:
            try:
                return search.search(d.conn, d.analysis, self._combos(), request, d.rules)
            except search.SearchError as e:
                raise Refused(str(e)) from e

    def oracle_tags(self, words: str, limit: int = 10):
        with self.deck.lock:
            return oracle_tags.find(self.deck.conn, words, limit)

    def what_if(self, add: list[str], cut: list[str]):
        d = self.deck
        request = WhatIfRequest(add=add, cut=cut, intent=d.intent, settings=d.settings)
        with d.lock:
            try:
                return what_if.compare(d.conn, d.analysis, request, d.rules, d.weights)
            except what_if.ChangeError as e:
                raise Refused(str(e)) from e
            except UnknownCardError as e:
                raise Refused(f"Unknown card ids: {', '.join(e.missing_ids)}") from e


def make_run(deck: data.Deck, number: int = 0) -> gate.Run:
    scope = Scope(message_id=number, deck_id=0, deck_version_id=deck.analysis.deck_version_id, decklist_hash="trial",
                  deck_name=deck.name, intent=deck.intent, extra_turn_threshold=deck.settings.extra_turn_threshold)
    return gate.Run(scope=scope, analysis=deck.analysis, client=LocalAnalysis(deck), cards=CardData(deck.conn_factory),
                    index=deck.index, catalogue=CATALOGUE, limits=LIMITS)


def brief(deck: data.Deck) -> str:
    from llm.agent import context
    return context.brief(make_run(deck))


# What each tool gave back, for the page. The steps the app saves have no results.
_results: dict[int, list[dict]] = {}
_run_tool = gate.run_tool


async def _recorded(run: gate.Run, tool: gate.Tool, args: dict[str, Any]) -> str:
    started = time.monotonic()
    text = await _run_tool(run, tool, args)
    _results.setdefault(id(run), []).append(
        {"tool": tool.name, "inputs": args, "result": text, "seconds": round(time.monotonic() - started, 2)})
    return text

gate.run_tool = _recorded      # loop looks it up on each call


def ask(provider, deck: data.Deck, question: str, number: int = 0, secret: str = "") -> dict:
    """One question from start to finish, in the calling thread. Always returns a record, also when it fails.
    `provider` is a GuardedProvider, or a model in the tests."""
    run, started, tokens = make_run(deck, number), time.monotonic(), []
    out: dict[str, Any] = {"question": question, "answer": None, "error": None, "cards": [], "notes": [], "changes": None}
    try:
        answer = loop.ask(run, question, [], provider, tokens.append)
        cards, notes, changes = check.finish(run, answer)
        out.update(answer=answer.text, cards=cards, notes=notes, changes=changes)
    except loop.ChatFailed as e:
        detail = f"{e} ({e.detail})" if e.detail else str(e)
        out["error"] = detail.replace(secret, "[key]") if secret else detail
    except gate.Stopped:
        out["error"] = "Stopped."
    finally:
        steps = _results.pop(id(run), [])
    return {**out, "steps": steps, "tokens": tokens, "sent_back": sorted(run.sent_back),
            "seconds": round(time.monotonic() - started, 1)}


def price(model: str) -> Callable[[list[loop.Tokens]], float]:
    return lambda tokens: sum(cost_of(model, t) for t in tokens)
