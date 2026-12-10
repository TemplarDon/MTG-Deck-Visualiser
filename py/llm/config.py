"""Settings for the llm service: rules/llm.yaml, overridden by environment variables. Owned by step 0."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

import yaml


def rules_dir() -> Path:
    env = os.environ.get("RULES_DIR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "rules"


@dataclass
class Price:
    input: float
    cached_input: float
    output: float


@dataclass
class Settings:
    api_key: str                      # empty -> AI is off
    base_url: str
    models: dict[str, str]            # purpose -> model id (card, escalation, summary, deep)
    monthly_cap_usd: float
    expensive_stop_ratio: float
    batch_size: int
    card_prompt_version: str
    review_prompt_version: str
    prices: dict[str, Price]
    unknown_price: Price
    api_url: str                      # where to POST /api/v1/internal/ai-ready

    @property
    def enabled(self) -> bool:
        return bool(self.api_key.strip())

    def price(self, model: str) -> Price:
        return self.prices.get(model, self.unknown_price)


def load(path: Path | str | None = None) -> Settings:
    p = Path(path) if path else rules_dir() / "llm.yaml"
    y = yaml.safe_load(p.read_text(encoding="utf-8"))
    env = os.environ.get
    models = dict(y["models"])
    for purpose, var in (("card", "LLM_CARD_MODEL"), ("escalation", "LLM_ESCALATION_MODEL"),
                         ("summary", "LLM_SUMMARY_MODEL"), ("deep", "LLM_DEEP_MODEL")):
        if env(var):
            models[purpose] = env(var)
    cap = float(env("LLM_MONTHLY_CAP_USD") or y["monthly_cap_usd"])
    return Settings(
        api_key=env("LLM_API_KEY", "") or "",
        base_url=(env("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/"),
        models=models,
        monthly_cap_usd=cap,
        expensive_stop_ratio=float(y.get("expensive_stop_ratio", 0.8)),
        batch_size=int(y["card_pass"]["batch_size"]),
        card_prompt_version=y["card_pass"]["prompt_version"],
        review_prompt_version=y["review"]["prompt_version"],
        prices={m: Price(**v) for m, v in (y.get("prices") or {}).items()},
        unknown_price=Price(**y["unknown"]),
        api_url=(env("API_URL") or "http://api:8000").rstrip("/"),
    )
