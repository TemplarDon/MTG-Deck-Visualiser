"""The only way a tool runs. Counts it, checks its inputs, times it, shortens the result and records it."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from llm.agent.analysis_client import AnalysisClient, OutOfDate, Refused
from llm.agent.cards import CardData
from llm.agent.catalogue import Catalogue
from llm.agent.limits import Limits
from llm.agent.names import CardIndex
from llm.agent.scope import Scope
from mtg_common.analysis_models import AnalysedCard, DeckAnalysis

log = logging.getLogger(__name__)


class Stopped(Exception):
    """Someone pressed Stop."""


class ToolError(Exception):
    """A tool can't do what was asked. `code` is not_found or bad_input."""

    def __init__(self, code: str, message: str, **more: Any):
        super().__init__(message)
        self.data = {"error": code, "message": message, **more}


class Inputs(BaseModel):
    """Base of every tool's inputs. An input that isn't listed is refused, so none is ignored without the AI knowing."""
    model_config = ConfigDict(extra="forbid")


@dataclass
class ToolResult:
    data: dict[str, Any]
    texts: dict[str, str] = field(default_factory=dict)   # oracle_id -> name, of the cards whose rules text is in data
    changes: dict[str, Any] | None = None                 # try_changes: what was tried, with both sides
    found: dict[str, str] = field(default_factory=dict)   # oracle_id -> name, of the cards this tool found, in its order
    found_by: dict[str, dict[str, Any]] = field(default_factory=dict)  # oracle_id -> the search inside the tool that
                                                          # found it, where that is not the tool's own inputs


# The tools whose cards count as found, and how the page names each. get_cards is not one: it reads a card the AI had
# already chosen.
FINDERS = {"search_cards": "search", "find_cards": "search", "find_similar": "search", "get_suggestions": "suggestions", "find_combos": "combos"}


@dataclass(frozen=True)
class Evidence:
    """How a card from outside the deck came into the answer."""
    source: str                          # a value of FINDERS, question or earlier_answer
    inputs: dict[str, Any] | None = None  # what the AI asked the tool for
    position: int | None = None          # 1 = the tool's first card


@dataclass
class Run:
    """One message: what its tools may read, and what has happened so far."""

    scope: Scope
    analysis: DeckAnalysis
    client: AnalysisClient
    cards: CardData
    index: CardIndex
    catalogue: Catalogue
    limits: Limits
    summary: Callable[[], list[dict] | None] = lambda: None       # the stored AI summary, if there is one
    notes: Callable[[], dict[str, str]] = lambda: {}              # oracle_id -> stored AI note
    stopped: Callable[[], bool] = lambda: False
    on_step: Callable[[list[dict]], None] = lambda steps: None    # called when a tool starts and when it ends
    steps: list[dict] = field(default_factory=list)
    calls: int = 0
    texts_given: set[str] = field(default_factory=set)            # cards whose rules text the AI was given
    changes: dict[str, Any] | None = None                         # the last try_changes
    deck_changes: list[dict] = field(default_factory=list)        # how the deck changed since the last finished turn
    given: list[str] = field(default_factory=list)                # everything the AI was told, to check figures against
    found: dict[str, Evidence] = field(default_factory=dict)      # oracle_id -> how the card was found; the first wins
    sent_back: set[str] = field(default_factory=set)              # cards the AI was told no search had found

    def __post_init__(self) -> None:
        self.in_deck: dict[str, AnalysedCard] = {c.oracle_id: c for c in self.analysis.cards if c.board.value != "maybe"}
        self.commanders = [i for i, c in self.in_deck.items() if c.board.value == "commander"]
        # Without a commander there are no colours to keep to yet.
        self.colours: set[str] | None = set(self.analysis.stats.color_identity) if self.commanders else None

    def check_stop(self) -> None:
        if self.stopped():
            raise Stopped

    def give(self, text: str, cards: dict[str, str]) -> None:
        """Note what the AI is told. Only cards still in the text after shortening count as looked up."""
        self.given.append(text)
        self.texts_given.update(i for i, name in cards.items() if f'"name":{as_json(name)}' in text)

    def note_found(self, oracle_id: str, evidence: Evidence) -> None:
        self.found.setdefault(oracle_id, evidence)

    def fits_colours(self, identity: list[str]) -> bool | None:
        return None if self.colours is None else set(identity or []) <= self.colours


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    inputs: type[Inputs]
    work: Callable[[Run, Any], ToolResult]

    def schema(self) -> dict[str, Any]:
        """The inputs as the AI is sent them: no titles, and an input that may be left out is not also offered as
        null. The gate still checks every call against the full model."""
        return _compact(self.inputs.model_json_schema())


def _compact(node: Any) -> Any:
    if isinstance(node, list):
        return [_compact(n) for n in node]
    if not isinstance(node, dict):
        return node
    out = {k: _compact(v) for k, v in node.items() if k != "title" and not (k == "default" and v is None)}
    kinds = out.get("anyOf")
    if kinds and len(kinds) == 2 and {"type": "null"} in kinds:
        [kind] = [k for k in kinds if k != {"type": "null"}]
        del out["anyOf"]
        out = {**kind, **out}
    return out


def as_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def shorten(data: dict[str, Any], limit: int) -> str:
    """The result as JSON within the limit. Whole cards are left out from the end of its card list first."""
    text = as_json(data)
    cards = data.get("cards")
    if len(text) > limit and isinstance(cards, list):
        kept = list(cards)
        while len(text) > limit and kept:
            kept.pop()
            text = as_json({**data, "cards": kept, "left_out": f"{len(cards) - len(kept)} more cards did not fit. Narrow the filters to see them."})
    if len(text) > limit:
        note = " [cut short]"
        text = text[:limit - len(note)] + note
    return text


def _problems(error: ValidationError) -> str:
    return "; ".join(f"{'.'.join(map(str, e['loc'])) or 'input'}: {e['msg']}" for e in error.errors())[:500]


async def run_tool(run: Run, tool: Tool, args: dict[str, Any]) -> str:
    """What the AI gets back. Raises only Stopped."""
    run.check_stop()
    run.calls += 1
    if run.calls > run.limits.tool_calls:
        return as_json({"error": "limit_reached", "message": "No more lookups for this message. Answer with what you have."})
    step = {"tool": tool.name, "inputs": args, "outcome": "running", "seconds": None}
    run.steps.append(step)
    run.on_step(run.steps)
    started = time.monotonic()
    result = ToolResult({})
    try:
        inputs = tool.inputs.model_validate(args)
        result = await asyncio.wait_for(asyncio.to_thread(tool.work, run, inputs), run.limits.tool_seconds)
    except ValidationError as e:
        result.data = {"error": "bad_input", "message": _problems(e)}
    except ToolError as e:
        result.data = e.data
    except Refused as e:
        result.data = {"error": "bad_input", "message": str(e)}
    except Exception as e:  # the AI is told, and the message carries on
        log.warning("chat message %s: %s failed: %s", run.scope.message_id, tool.name, type(e).__name__)
        reason = "The deck changed while you were answering." if isinstance(e, OutOfDate) else "This could not be read just now."
        result.data = {"error": "unavailable", "message": reason}
    text = shorten(result.data, run.limits.result_characters)
    run.give(text, result.texts)
    # Only cards still in the text after shortening: the AI never saw the others.
    shown = [i for i, name in result.found.items() if as_json(name) in text]
    for position, oracle_id in enumerate(shown, 1):
        run.note_found(oracle_id, Evidence(FINDERS[tool.name], result.found_by.get(oracle_id, dict(args)), position))
    if result.changes:
        run.changes = result.changes
    step.update(outcome=result.data.get("error", "ok"), seconds=round(time.monotonic() - started, 2))
    run.on_step(run.steps)
    return text
