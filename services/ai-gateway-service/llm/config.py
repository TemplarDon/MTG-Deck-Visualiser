"""Settings for the llm service.

Every AI setting comes from the environment (.env); there are no built-in defaults. If any required variable is
missing, the AI stays off and `off_message` names what is missing. There is no spending cap or pricing: token
counts are logged in llm.usage for information only. config/rules/llm.yaml holds non-provider tuning (batch size, prompt versions).

Required variables (see .env.example):
  LLM_BASE_URL            OpenAI-compatible base URL, e.g. https://api.openai.com/v1
  LLM_API_KEY             the provider key (use any non-empty text for a local server that needs none)
  LLM_CARD_MODEL          model for the card pass
  LLM_ESCALATION_MODEL    model for low-confidence or invalid card answers
  LLM_SUMMARY_MODEL       model for the automatic deck summary
  LLM_DEEP_MODEL          model for the deep review (only when the user asks)

Optional (left out of the request when blank, so the provider's own behaviour applies):
  LLM_MAX_OUTPUT_TOKENS   sent as max_completion_tokens; must leave room for a reasoning model's thinking
  LLM_REASONING_EFFORT    sent as reasoning_effort (OpenAI reasoning models: minimal, low, medium, high)
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml

PURPOSES = ("card", "escalation", "summary", "deep")
REQUIRED = (
    "LLM_BASE_URL", "LLM_API_KEY",
    "LLM_CARD_MODEL", "LLM_ESCALATION_MODEL", "LLM_SUMMARY_MODEL", "LLM_DEEP_MODEL",
)
# For the deck chat only. Without ANALYSIS_URL the chat is off and everything else works.
#   ANALYSIS_URL            deck-analysis-service, set in docker-compose.yml
#   LLM_CHAT_MODEL          model for the chat; LLM_DEEP_MODEL when blank
OPTIONAL = ("LLM_MAX_OUTPUT_TOKENS", "LLM_REASONING_EFFORT")


def rules_dir() -> Path:
    env = os.environ.get("RULES_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[3] / "config" / "rules"


@dataclass
class Settings:
    api_key: str
    base_url: str
    models: dict[str, str]            # purpose -> model id (card, escalation, summary, deep)
    batch_size: int
    card_prompt_version: str
    review_prompt_version: str
    api_url: str                      # where to POST /api/v1/internal/ai-ready
    max_output_tokens: int | None = None   # LLM_MAX_OUTPUT_TOKENS; None -> not sent
    reasoning_effort: str | None = None    # LLM_REASONING_EFFORT; None -> not sent
    missing: list[str] = field(default_factory=list)   # required variables that are not set (or invalid)
    note_prompt_version: str = "note-v1"
    reason_prompt_version: str = "reason-v1"
    reason_daily_limit: int = 50
    analysis_url: str = ""
    chat_model: str = ""

    @property
    def enabled(self) -> bool:
        return not self.missing

    @property
    def off_message(self) -> str:
        if not self.missing:
            return ""
        return "AI is off: set " + ", ".join(self.missing) + " in .env, then run docker compose up -d ai-gateway-service."


def load(path: Path | str | None = None) -> Settings:
    p = Path(path) if path else rules_dir() / "llm.yaml"
    y = yaml.safe_load(p.read_text(encoding="utf-8"))
    env = {k: (os.environ.get(k) or "").strip() for k in REQUIRED + OPTIONAL}
    missing = [k for k in REQUIRED if not env[k]]
    max_tokens: int | None = None
    if env["LLM_MAX_OUTPUT_TOKENS"]:
        try:
            max_tokens = int(env["LLM_MAX_OUTPUT_TOKENS"])
            if max_tokens <= 0:
                raise ValueError
        except ValueError:
            missing.append("LLM_MAX_OUTPUT_TOKENS (must be a whole number above 0)")
    return Settings(
        api_key=env["LLM_API_KEY"],
        base_url=env["LLM_BASE_URL"].rstrip("/"),
        models={purpose: env[f"LLM_{purpose.upper()}_MODEL"] for purpose in PURPOSES},
        batch_size=int(y["card_pass"]["batch_size"]),
        card_prompt_version=y["card_pass"]["prompt_version"],
        review_prompt_version=y["review"]["prompt_version"],
        api_url=(os.environ.get("API_URL") or "http://hub-api-server:8000").rstrip("/"),
        max_output_tokens=max_tokens,
        reasoning_effort=env["LLM_REASONING_EFFORT"] or None,
        missing=missing,
        note_prompt_version=y["deck_notes"]["prompt_version"],
        reason_prompt_version=y["suggestion_reasons"]["prompt_version"],
        reason_daily_limit=int(y["suggestion_reasons"]["daily_limit"]),
        analysis_url=(os.environ.get("ANALYSIS_URL") or "").strip().rstrip("/"),
        chat_model=(os.environ.get("LLM_CHAT_MODEL") or "").strip() or env["LLM_DEEP_MODEL"],
    )
