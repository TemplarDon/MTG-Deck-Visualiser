"""Tools that look beyond the deck: search_cards, find_tags, get_cards, find_combos."""

from __future__ import annotations

from pydantic import Field

from llm.agent.gate import Inputs, Run, Tool, ToolError, ToolResult
from llm.agent.tools.common import resolve, resolve_all

SEARCH_LIMIT = 15
COMBO_LIMIT = 10
JOBS = "ramp, card_advantage, removal, board_wipes, counterspells, protection, tutors"


class SearchCards(Inputs):
    words: str | None = Field(None, max_length=200, description="Words that must all be in the card's name or rules text.")
    job: str | None = Field(None, description=f"What the card does: {JOBS}.")
    theme: str | None = Field(None, description="A deck theme or mechanic by its name in the app, e.g. Aristocrats. The deck need not have it yet.")
    oracle_tags: list[str] | None = Field(None, max_length=5, description="1 to 5 Scryfall oracle tags from find_tags. A card needs one of them.")
    card_type: str | None = Field(None, max_length=60, description="Words that must all be in the type line, e.g. Artifact Creature.")
    min_mana_value: float | None = Field(None, ge=0)
    max_mana_value: float | None = Field(None, ge=0)
    most_played_first: bool = Field(False, description="true ranks by popularity alone, for finding staples. false ranks by fit with the deck's themes.")


def search_cards(run: Run, inputs: SearchCards) -> ToolResult:
    asked = inputs.model_dump(exclude_none=True)
    asked = {k: v.strip() if isinstance(v, str) else v for k, v in asked.items()}
    if "oracle_tags" in asked:
        asked["oracle_tags"] = [t.strip().lower() for t in asked["oracle_tags"] if t.strip()]
    asked = {k: v for k, v in asked.items() if v not in ("", [])}
    if set(asked) <= {"most_played_first"}:
        raise ToolError("bad_input", "Give at least one filter.")
    if "words" in asked:
        asked["text"] = asked.pop("words")
    if "job" in asked:
        asked["job"] = asked["job"].lower().replace(" ", "_")
    found = run.client.search({**asked, "limit": SEARCH_LIMIT})
    data = {"total": found.total, "cards": [{
        "name": c.name, "mana_cost": c.mana_cost, "mana_value": c.cmc, "type": c.type_line, "text": c.oracle_text,
        "game_changer": c.game_changer, "over_target_bracket": c.over_bracket, "supports_themes": c.themes,
        "popularity_rank": c.edhrec_rank, "approx_price_usd": c.price_usd} for c in found.cards]}
    if run.colours is None:
        data["note"] = "The deck has no commander yet, so only colourless cards were searched."
    named = {c.oracle_id: c.name for c in found.cards}
    return ToolResult(data, texts=named, found=named)


class FindTags(Inputs):
    words: str = Field(min_length=1, max_length=200, description="What the cards do, in a few words, e.g. copy abilities or cost reducer.")


def find_tags(run: Run, inputs: FindTags) -> ToolResult:
    tags = run.client.oracle_tags(inputs.words)
    if not tags:
        raise ToolError("not_found", "No tag matches these words. Try other words, or search by words in the text.")
    return ToolResult({"tags": [{"tag": t.slug, "about": t.description, "cards": t.cards} for t in tags]})


class GetCards(Inputs):
    names: list[str] = Field(min_length=1, max_length=5, description="1 to 5 card names.")


def get_cards(run: Run, inputs: GetCards) -> ToolResult:
    ids, missing = resolve(run, inputs.names)
    if not ids:
        raise ToolError("not_found", "No card has this name.", not_found=missing)
    details = run.cards.details(ids, rulings=4)
    cards = [{**d, "fits_deck_colours": run.fits_colours(d["colour_identity"]), "in_deck": i in run.in_deck}
             for i, d in details.items()]
    data = {"cards": cards}
    if missing:
        data = {"not_found": missing, **data}
    return ToolResult(data, texts={i: d["name"] for i, d in details.items()})


class FindCombos(Inputs):
    names: list[str] = Field(min_length=1, max_length=3, description="1 to 3 card names. Finds combos that use all of them.")


def find_combos(run: Run, inputs: FindCombos) -> ToolResult:
    ids = resolve_all(run, inputs.names)
    combos, total, blocked = run.cards.combos(
        ids, list(run.in_deck), run.commanders, None if run.colours is None else sorted(run.colours), COMBO_LIMIT)

    def names(cards: list[str], in_deck: bool) -> list[str]:
        return [run.index.names.get(i, "unknown card") for i in cards if (i in run.in_deck) == in_deck]
    missing = {i: run.index.names[i] for c in combos for i in c["cards"] if i not in run.in_deck and i in run.index.names}
    return ToolResult(found=missing, data={
        "total": total, "left_out_illegal_or_off_colour": blocked,
        "combos": [{"in_deck": names(c["cards"], True), "missing": names(c["cards"], False), "makes": c["produces"],
                    "mana": c["mana_needed"], "two_card_combo": c["card_count"] == 2, "steps": c["description"][:400]}
                   for c in combos]})


TOOLS = (
    Tool("search_cards",
         "Find real cards that are not in the deck, by any mix of filters, oracle_tags included. Only legal cards in the deck's colours come "
         "back, with their full text: best fit for the deck's themes first, or most played first. Up to 15, and `total` says how many match.",
         SearchCards, search_cards),
    Tool("find_tags",
         "Scryfall oracle tags that match a few words about what cards do, with how many cards have each. Give the tags "
         "to search_cards as oracle_tags. Finds no cards itself.",
         FindTags, find_tags),
    Tool("get_cards",
         "Read cards by name: the deck's own cards, and cards a search, suggestion or combo gave you, or the owner named. "
         "Full text, cost, legality, Game Changer, approximate price, popularity rank (1 is the most played), rulings, "
         "and whether they fit the deck. It reads cards; it does not find new ones.",
         GetCards, get_cards),
    Tool("find_combos",
         "Known combos that use the named cards: what they make, and which pieces the deck has and lacks. Those with the "
         "fewest missing pieces come first. Card texts are not included.",
         FindCombos, find_combos),
)
