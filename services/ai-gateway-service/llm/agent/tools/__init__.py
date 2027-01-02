"""The chat's eleven tools. They only read, and none takes a deck, version or conversation number."""

from llm.agent.tools import cards, deck

TOOLS = (*cards.TOOLS, *deck.TOOLS)
