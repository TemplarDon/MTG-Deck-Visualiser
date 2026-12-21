"""Plain data types shared by the analysis modules. Owned by step 0; agents use them, never edit them.

Pure modules (deck.py, synergy.py, themes.py, bracket.py, power.py) take these types as input and return
Pydantic models from mtg_common.analysis_models (the API contract) as output.
"""

from __future__ import annotations

from dataclasses import dataclass, field

ENABLER = "enabler"
PAYOFF = "payoff"
ORACLE_TAG = "oracle_tag"  # tag source: a Scryfall Oracle Tag

# Bracket signal ids (see bracket_signals in config/rules/keywords.yaml)
EXTRA_TURN = "extra_turn"
MASS_LAND_DENIAL = "mass_land_denial"


@dataclass(frozen=True)
class CardTag:
    keyword: str   # keyword id, e.g. "sac_outlet"
    role: str      # "enabler" | "payoff"
    source: str    # "regex" | "oracle_tag"


@dataclass
class DeckCard:
    """One distinct card in a deck version, joined with its card data and baseline tags."""

    oracle_id: str
    name: str
    qty: int
    board: str                       # "commander" | "main" | "maybe"
    type_line: str
    cmc: float
    mana_cost: str = ""
    oracle_text: str = ""
    color_identity: list[str] = field(default_factory=list)
    game_changer: bool = False
    legal_commander: bool = True
    image_uris: dict | None = None
    tags: list[CardTag] = field(default_factory=list)
    signals: set[str] = field(default_factory=set)   # EXTRA_TURN, MASS_LAND_DENIAL
    oracle_tags: set[str] = field(default_factory=set)  # Scryfall Oracle Tag slugs
    # (keyword, role) pairs the card pass added to this card, whatever the keyword. ai_keywords.apply reads
    # them for AI-made keywords, which merge() cannot keep (they are not in the curated rules).
    ai_adds: list[tuple[str, str]] = field(default_factory=list)

    @property
    def is_land(self) -> bool:
        # The front face decides: "Land" in the part before " // ".
        return "Land" in self.type_line.split(" // ")[0]

    @property
    def in_deck(self) -> bool:
        """Commander and main count for stats and synergy; maybe-board cards do not."""
        return self.board in ("commander", "main")

    def keywords(self) -> set[str]:
        return {t.keyword for t in self.tags}


@dataclass(frozen=True)
class DeckCombo:
    """A Commander Spellbook combo whose cards are all in the deck."""

    id: str
    card_count: int
    oracle_ids: tuple[str, ...]
    produces: tuple[str, ...] = ()
    bracket_tag: str | None = None
    description: str | None = None
    mana_needed: str | None = None
