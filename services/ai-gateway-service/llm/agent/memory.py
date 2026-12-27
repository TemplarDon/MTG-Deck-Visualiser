"""The AI's notes on the older turns of a conversation, in a fixed format."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class Memory(BaseModel):
    model_config = ConfigDict(extra="forbid")
    goals: list[str] = Field(description="What the owner wants from this deck.")
    rules: list[str] = Field(description="The owner's own wishes and limits, such as a budget or cards they won't play.")
    decisions: list[str] = Field(description="What the owner agreed to or turned down, with the reason.")
    open_ideas: list[str] = Field(description="Ideas and questions that were raised and not settled.")
    understanding: list[str] = Field(description="What was worked out about how this deck plays.")

    def as_text(self) -> str:
        titles = {"goals": "What the owner wants", "rules": "The owner's wishes and limits", "decisions": "Decided",
                  "open_ideas": "Not settled", "understanding": "About the deck"}
        return "\n".join(f"{title}: {' | '.join(items)}" for name, title in titles.items() if (items := getattr(self, name)))
