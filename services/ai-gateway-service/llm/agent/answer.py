"""The fixed format of the AI's answer. OpenAI holds it to this schema, so every field is required."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class AnswerCard(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(description="The card's full name.")
    role: Literal["add", "cut", "keep", "mention"] = Field(
        description="add: put it in the deck. cut: take it out. keep: it was in question and should stay. mention: only named.")
    reason: str | None = Field(description="One sentence about this deck. null only for a mention.")


class Answer(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(description="The answer. Reasons for single cards go in cards, not here.")
    cards: list[AnswerCard] = Field(description="Every card named in the answer, once, best first.")


def cards_line(cards: list[dict]) -> str:
    """The cards of an old answer in one line by role, for the history. Empty when there are none."""
    parts = []
    for role, words in (("add", "Cards to add"), ("cut", "Cards to cut"), ("keep", "Cards to keep")):
        if names := [c["name"] for c in cards if c["role"] == role]:
            parts.append(f"{words}: {', '.join(names)}.")
    return " ".join(parts)
