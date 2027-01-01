"""The agent loop: a question in, an answer out. The only file that imports the AI SDK (Pydantic AI)."""

from __future__ import annotations

import asyncio
import logging
import hashlib
import json
import os
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

os.environ.update(PYDANTIC_AI_NO_VERSION_CHECK="1", PYDANTIC_AI_NO_BANNER="1")

from openai import APITimeoutError, AsyncOpenAI  # noqa: E402
from pydantic import ValidationError  # noqa: E402
from pydantic_ai import Agent, AgentRetries, ModelRetry, NativeOutput, RunContext, UsageLimits  # noqa: E402
from pydantic_ai import Tool as SdkTool  # noqa: E402
from pydantic_ai.capabilities import AbstractCapability  # noqa: E402
from pydantic_ai.exceptions import UnexpectedModelBehavior, UsageLimitExceeded  # noqa: E402
from pydantic_ai.messages import ModelRequest, ModelResponse, TextPart, UserPromptPart  # noqa: E402
from pydantic_ai.models import Model  # noqa: E402
from pydantic_ai.models.openai import OpenAIResponsesModel  # noqa: E402
from pydantic_ai.models.wrapper import WrapperModel  # noqa: E402
from pydantic_ai.providers.openai import OpenAIProvider  # noqa: E402

from llm.agent import check, context, gate  # noqa: E402
from llm.agent.answer import Answer  # noqa: E402
from llm.agent.gate import Run  # noqa: E402
from llm.agent.memory import Memory  # noqa: E402
from llm.agent.tools import TOOLS  # noqa: E402

log = logging.getLogger(__name__)

PROMPT, MEMORY_PROMPT = ((Path(__file__).resolve().parent / name).read_text(encoding="utf-8").strip()
                         for name in ("prompt.md", "memory.md"))
MEMORY_SECONDS = 45
MEMORY_TOKENS = 2000          # output, thinking included


def _prompt_version() -> str:
    """Changes by itself with the prompt, the tools or the answer format."""
    parts = [PROMPT, MEMORY_PROMPT, Answer.model_json_schema(), Memory.model_json_schema(), *((t.name, t.description, t.inputs.model_json_schema()) for t in TOOLS)]
    return "chat-" + hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:12]


PROMPT_VERSION = _prompt_version()


class ChatFailed(Exception):
    """No answer. The message is a plain sentence for the page; `detail` is for the log and may quote the provider's error."""

    def __init__(self, message: str, detail: str = ""):
        super().__init__(message)
        self.detail = detail


@dataclass(frozen=True)
class Tokens:
    """One AI call, as reported by the provider. input includes cached."""
    input: int
    cached: int
    output: int


@dataclass
class _Progress:
    """What has happened to the answer. The lookup check and the format each get one try of their own."""
    draft: Answer | None = None      # an answer that was sent back; still better than none
    broken: int = 0


class _Counted(WrapperModel):
    """Reports the tokens of each AI call at once."""

    def __init__(self, wrapped: Model, on_tokens: Callable[[Tokens], None]):
        super().__init__(wrapped)
        self._on_tokens = on_tokens

    async def request(self, messages, model_settings, model_request_parameters):
        try:
            response = await super().request(messages, model_settings, model_request_parameters)
        except BaseException as e:
            # Cut off by the deadline. The provider may charge for it but gives no count, so the message still counts.
            if isinstance(e, asyncio.CancelledError) or _timed_out(e):
                self._on_tokens(Tokens(0, 0, 0))
            raise
        u = response.usage
        self._on_tokens(Tokens(u.input_tokens, u.cache_read_tokens, u.output_tokens))
        return response


class _Watched(_Counted):
    """Also looks whether someone pressed Stop before each call, and gives a broken answer one more try."""

    def __init__(self, wrapped: Model, run: Run, progress: _Progress, on_tokens: Callable[[Tokens], None]):
        super().__init__(wrapped, on_tokens)
        self._run, self._progress = run, progress

    async def request(self, messages, model_settings, model_request_parameters):
        self._run.check_stop()
        response = await super().request(messages, model_settings, model_request_parameters)
        if not response.tool_calls and not _readable(response.text or ""):
            self._progress.broken += 1
            if self._progress.broken > 1:
                raise UnexpectedModelBehavior("the answer broke the format twice")
        return response


def _timed_out(e: BaseException) -> bool:
    """The SDK wraps the OpenAI client's own timeout in an error of its own."""
    return isinstance(e, (TimeoutError, APITimeoutError)) or isinstance(e.__cause__, APITimeoutError)


def _readable(text: str) -> bool:
    try:
        Answer.model_validate_json(text)
    except ValidationError:
        return False
    return True


@dataclass
class _Deps:
    run: Run
    progress: _Progress


class _ToolsUntilTheLimit(AbstractCapability):
    """No tools on the last AI call, or once the tool calls or tokens are used up, so the AI has to answer."""

    async def prepare_tools(self, ctx: RunContext[_Deps], tool_defs):
        run = ctx.deps.run
        limits = run.limits
        used_up = (ctx.usage.requests >= limits.ai_calls - 1 or run.calls >= limits.tool_calls
                   or ctx.usage.input_tokens >= limits.input_tokens)
        return [] if used_up else tool_defs


def _sdk_tool(tool: gate.Tool) -> SdkTool:
    async def call(ctx: RunContext[_Deps], **args: Any) -> str:
        return await gate.run_tool(ctx.deps.run, tool, args)
    return SdkTool.from_schema(call, tool.name, tool.description, tool.inputs.model_json_schema(), takes_ctx=True)


# Two retries for the answer: one for the lookup check, one for a broken format (see _Progress). Tool inputs are checked
# by the gate, so the SDK's own tool retries are only for calls it can't read at all.
_agent = Agent(deps_type=_Deps, tools=[_sdk_tool(t) for t in TOOLS], capabilities=[_ToolsUntilTheLimit()],
               output_type=NativeOutput(Answer, strict=True), retries=AgentRetries(tools=3, output=2))


@_agent.instructions
def _instructions(ctx: RunContext[_Deps]) -> str:
    return f"{PROMPT}\n\n# The deck\n{context.brief(ctx.deps.run)}"


@_agent.output_validator
async def _check(ctx: RunContext[_Deps], answer: Answer) -> Answer:
    """Sends the answer back once when a card in it was not looked up or can't be right, if an AI call is left."""
    run, progress = ctx.deps.run, ctx.deps.progress
    if progress.draft is not None or ctx.usage.requests >= run.limits.ai_calls:
        return answer
    try:
        message = await asyncio.to_thread(check.correction, run, answer)
    except Exception as e:  # the answer is paid for: keep it, and let the page mark what is unchecked
        log.warning("chat message %s: check failed: %s", run.scope.message_id, type(e).__name__)
        return answer
    if message is None:
        return answer
    progress.draft = answer
    raise ModelRetry(message)


@dataclass(frozen=True)
class Provider:
    base_url: str
    api_key: str
    model: str
    reasoning_effort: str | None = None

    @asynccontextmanager
    async def open(self, seconds: float, output_tokens: int):
        """A client for this message only: one can't safely be shared between event loops. It never retries by itself."""
        async with AsyncOpenAI(base_url=self.base_url, api_key=self.api_key, max_retries=0,
                               timeout=seconds) as client:
            settings: dict[str, Any] = {"openai_store": False, "max_tokens": output_tokens}
            if self.reasoning_effort:
                settings["openai_reasoning_effort"] = self.reasoning_effort
            yield OpenAIResponsesModel(self.model, provider=OpenAIProvider(openai_client=client), settings=settings)


def ask(run: Run, question: str, turns: list[context.Turn], provider: Provider | Model,
        on_tokens: Callable[[Tokens], None] = lambda t: None, memory: Memory | None = None) -> Answer:
    """Runs one message in its own event loop. Raises ChatFailed or gate.Stopped. Tests pass a fake model as provider."""
    return asyncio.run(_ask(run, question, turns, provider, on_tokens, memory))


async def _ask(run: Run, question: str, turns, provider, on_tokens, memory) -> Answer:
    pairs = context.history(turns, memory)
    earlier = [m for q, a in pairs for m in (ModelRequest([UserPromptPart(q)]), ModelResponse([TextPart(a)]))]
    asked = context.question(run, question)
    check.note_given(run, question, turns)
    run.given += [context.brief(run), asked, *(part for pair in pairs for part in pair)]
    progress = _Progress()

    async def go(model: Model) -> Answer:
        result = await _agent.run(asked, message_history=earlier, deps=_Deps(run, progress),
                                  model=_Watched(model, run, progress, on_tokens),
                                  usage_limits=UsageLimits(request_limit=run.limits.ai_calls))
        return result.output
    try:
        async with asyncio.timeout(run.limits.message_seconds):
            if isinstance(provider, Provider):
                async with provider.open(run.limits.message_seconds, run.limits.output_tokens) as model:
                    return await go(model)
            return await go(provider)
    except gate.Stopped:
        raise
    except Exception as e:
        if progress.draft is not None:
            log.warning("chat message %s: no corrected answer (%s), keeping the first", run.scope.message_id, type(e).__name__)
            return progress.draft
        raise _failure(e) from e


def _failure(e: Exception) -> ChatFailed:
    if _timed_out(e):
        return ChatFailed("The answer took too long. Try again, or ask about less at once.", type(e).__name__)
    if isinstance(e, (UnexpectedModelBehavior, UsageLimitExceeded)):   # its text can quote the answer, so only the type
        return ChatFailed("The AI's answer could not be read. Try again.", type(e).__name__)
    return ChatFailed("The AI service did not answer. Try again in a few minutes.", f"{type(e).__name__}: {str(e)[:300]}")


_note_taker = Agent(output_type=NativeOutput(Memory, strict=True), instructions=MEMORY_PROMPT, retries=AgentRetries(output=1))


def take_notes(memory: Memory | None, turns: list[context.Turn], provider: Provider | Model,
               on_tokens: Callable[[Tokens], None]) -> Memory:
    """Folds older turns into the conversation's notes. One AI call, or two when the first breaks the format."""
    told = [f"# Notes so far\n{memory.as_text() if memory else 'None yet.'}", "# Turns to add"]
    told += [f"Owner: {q}\nHelper: {a}{_reasons(t)}" for (q, a), t in zip(context.history(turns), turns, strict=True)]

    async def go() -> Memory:
        async with asyncio.timeout(MEMORY_SECONDS):
            if isinstance(provider, Provider):
                async with provider.open(MEMORY_SECONDS, MEMORY_TOKENS) as model:
                    return (await _note_taker.run("\n\n".join(told), model=_Counted(model, on_tokens))).output
            return (await _note_taker.run("\n\n".join(told), model=_Counted(provider, on_tokens))).output
    return asyncio.run(go())


def _reasons(turn: context.Turn) -> str:
    """Why each card was recommended. The chat itself doesn't get these again, so this is the last chance to keep them."""
    given = [f"{c['name']}: {c['reason']}" for c in turn.cards if c.get("reason")]
    return "\nReasons: " + " | ".join(given) if given else ""
