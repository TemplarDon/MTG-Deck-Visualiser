"""Settings for the llm service.

Every AI setting comes from the environment (.env); there are no built-in defaults. If any required variable is
missing, the AI stays off and `off_message` names what is missing. There is no spending cap or pricing: token
counts are logged in llm.usage for information only. rules/llm.yaml holds non-provider tuning (batch size, prompt versions).

Required variables (see .env.example):
  LLM_BASE_URL            OpenAI-compatible base URL, e.g. https://api.openai.com/v1
  LLM_API_KEY             the provider key (use any non-empty text for a local server that needs none)
  LLM_CARD_MODEL          model for the card pass
  LLM_ESCALATION_MODEL    model for low-confidence or invalid card answers
  LLM_SUMMARY_MODEL       model for the automatic deck summary
  LLM_DEEP_MODEL          model for the deep review (only when the user asks)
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


def rules_dir() -> Path:
    env = os.environ.get("RULES_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "rules"


@dataclass
class Settings:
    api_key: str
    base_url: str
    models: dict[str, str]            # purpose -> model id (card, escalation, summary, deep)
    batch_size: int
    card_prompt_version: str
    review_prompt_version: str
    api_url: str                      # where to POST /api/v1/internal/ai-ready
    missing: list[str] = field(default_factory=list)   # required variables that are not set

    @property
    def enabled(self) -> bool:
        return not self.missing

    @property
    def off_message(self) -> str:
        if not self.missing:
            return ""
        return "AI is off: set " + ", ".join(self.missing) + " in .env, then run docker compose up -d llm."


def load(path: Path | str | None = None) -> Settings:
    p = Path(path) if path else rules_dir() / "llm.yaml"
    y = yaml.safe_load(p.read_text(encoding="utf-8"))
    env = {k: (os.environ.get(k) or "").strip() for k in REQUIRED}
    return Settings(
        api_key=env["LLM_API_KEY"],
        base_url=env["LLM_BASE_URL"].rstrip("/"),
        models={purpose: env[f"LLM_{purpose.upper()}_MODEL"] for purpose in PURPOSES},
        batch_size=int(y["card_pass"]["batch_size"]),
        card_prompt_version=y["card_pass"]["prompt_version"],
        review_prompt_version=y["review"]["prompt_version"],
        api_url=(os.environ.get("API_URL") or "http://api:8000").rstrip("/"),
        missing=[k for k in REQUIRED if not env[k]],
    )
