"""For the chat tests: a fake deck-analysis-service that replays data/chat_analysis.json, and a scripted fake AI."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path

import httpx
from pydantic_ai import models
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import FunctionModel
from pydantic_ai.usage import RequestUsage

from llm.agent import catalogue, limits
from llm.agent.analysis_client import AnalysisClient
from llm.agent.cards import CardData
from llm.agent.gate import Run
from llm.agent.names import NameCache
from llm.agent.scope import Scope
from mtg_common.analysis_models import Intent

models.ALLOW_MODEL_REQUESTS = False      # no test may reach a real AI

DATA = json.loads((Path(__file__).parent / "data" / "chat_analysis.json").read_text(encoding="utf-8"))
DECK_ID = 7_654_321
TAGS = [{"slug": "land-ramp", "label": "land ramp", "description": "Puts lands onto the battlefield.", "cards": 25},
        {"slug": "ramp", "label": "ramp", "cards": 40}]


class FakeAnalysis:
    """Answers for one deck, and keeps every request. `break_with` makes it fail; `search_reply`, given the request
    body, answers a search in place of the replayed one."""

    def __init__(self, deck: str):
        self.data = DATA[deck]
        self.requests: list[tuple[str, str, dict | None]] = []
        self.break_with: Exception | tuple[int, str] | None = None
        self.search_reply = None

    def __call__(self, request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content) if request.content else None
        self.requests.append((request.method, request.url.path, body))
        if isinstance(self.break_with, Exception):
            raise self.break_with
        if self.break_with:
            status, message = self.break_with
            return httpx.Response(status, json={"error": {"code": "x", "message": message}})
        end = request.url.path.rsplit("/", 1)[1]
        if end == "search" and self.search_reply is not None:
            return httpx.Response(200, json=self.search_reply(body))
        if end == "oracle-tags":
            return httpx.Response(200, json={"tags": [t for t in TAGS if request.url.params["q"] in t["slug"]]})
        return httpx.Response(200, json=self.data[{"engine": "suggestions", "what-if": "what_if", "search": "search"}.get(end, "analysis")])


def make_run(deck: str, conn_factory, *, limit: dict | None = None, **more) -> tuple[Run, FakeAnalysis]:
    service = FakeAnalysis(deck)
    version = service.data["analysis"]["deck_version_id"]
    scope = Scope(message_id=1, deck_id=DECK_ID, deck_version_id=version, decklist_hash="hash-of-the-list",
                  deck_name="Test deck", intent=Intent(target_bracket=3), extra_turn_threshold=2,
                  trial_add=more.pop("trial_add", ()), trial_cut=more.pop("trial_cut", ()))
    client = AnalysisClient("http://analysis", scope, httpx.MockTransport(service))
    run = Run(scope=scope, analysis=client.analysis(), client=client, cards=CardData(conn_factory),
              index=NameCache(conn_factory).get(), catalogue=catalogue.load(),
              limits=replace(limits.load(), **(limit or {})), **more)
    service.requests.clear()
    return run, service


def final(text: str = "Done.", cards: list | None = None) -> str:
    return json.dumps({"text": text, "cards": cards or []})


def scripted(*turns, tokens: int = 1000):
    """A fake AI that takes the turns in order and repeats the last: a string is its answer, a list its tool calls.
    Without tools it always answers. Returns it with what it saw: (tool names, everything sent) per call."""
    seen: list[tuple[list[str], str]] = []

    def reply(messages, info):
        seen.append(([t.name for t in info.function_tools], repr(messages) + repr(info)))
        turn = turns[min(len(seen), len(turns)) - 1]
        if not info.function_tools and not isinstance(turn, str):
            turn = final("Final.")
        parts = [TextPart(turn)] if isinstance(turn, str) else [ToolCallPart(name, args) for name, args in turn]
        return ModelResponse(parts=parts, usage=RequestUsage(input_tokens=tokens, cache_read_tokens=100, output_tokens=50))
    # OpenAI's models support a strict answer format; the fake has to say so.
    return FunctionModel(reply, profile={"supports_json_schema_output": True}), seen
