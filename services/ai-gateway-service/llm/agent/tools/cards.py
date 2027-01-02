"""Tools that look beyond the deck: find_cards, find_similar, search_cards, find_tags, get_cards, find_combos."""

from __future__ import annotations

import re
from typing import Any

from pydantic import Field

from mtg_common.analysis_models import FoundCard

from llm.agent.gate import Inputs, Run, Tool, ToolError, ToolResult
from llm.agent.tools.common import resolve, resolve_all

SEARCH_LIMIT = 15
TAGS_SHOWN = 40          # find_cards with about: every tag the lookup matches, up to this
PREVIEW = 10             # find_cards with about: cards having the most of those tags, and cards by the words
CHOSEN_TAGS = 10         # find_cards with tags: at most this many
TAGGED_SHOWN = 25        # find_cards with tags: cards shown by name. With 10 texts this stays under the result limit
TAGGED_WITH_TEXT = 10    # find_cards with tags: of those, the first ones also with their text
ABOUT_SHOWN = 60         # characters of a tag's description
SIMILAR_SHOWN = 20       # find_similar: cards shown by name. Its cards have long texts, so fewer than find_cards
SIMILAR_WITH_TEXT = 8
SIMILAR_TAGS = 3         # find_similar: shared tags shown per card, and 10 of the card's own
# Left out of find_cards' word search, which needs every word in a card's text.
SMALL_WORDS = frozenset("""a an and any are as at be by can card cards do does for from have help i in into is it its let
    lets me my of on or so than that the their them these they this those to up use way ways what when which while who
    with work works you your""".split())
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


class FindCards(Inputs):
    about: str | None = Field(None, max_length=200, description=(
        "What the cards do, in the words cards use, e.g. cast cards from opponents or costs less. Gives tags to "
        "choose from and a first look at cards."))
    tags: list[str] | None = Field(None, max_length=CHOSEN_TAGS, description=(
        "1 to 10 tags you chose from an earlier find_cards result. Searches all of them."))
    job: str | None = Field(None, description=f"What the card does: {JOBS}.")
    card_type: str | None = Field(None, max_length=60, description="Words that must all be in the type line, e.g. Artifact Creature.")
    min_mana_value: float | None = Field(None, ge=0)
    max_mana_value: float | None = Field(None, ge=0)


def _filters(inputs: Inputs) -> dict[str, Any]:
    out = {k: v for k, v in inputs.model_dump(include={"job", "card_type", "min_mana_value", "max_mana_value"},
                                               exclude_none=True).items() if v != ""}
    if "job" in out:
        out["job"] = out["job"].strip().lower().replace(" ", "_")
    return out


def _text_words(about: str) -> str:
    """The words of about that a card's text would have: no small words, and no plural s, so "opponents" also finds
    "opponent's"."""
    words = [w for w in re.findall(r"[a-z0-9]+(?:'[a-z]+)?", about.lower()) if w not in SMALL_WORDS]
    return " ".join(dict.fromkeys(w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w
                                  for w in words))


def _card(c: FoundCard, found_by: str, text: bool) -> dict[str, Any]:
    out = {"name": c.name, "found_by": found_by, "mana_cost": c.mana_cost, "type": c.type_line}
    if text:
        out["text"] = c.oracle_text
    return {**out, "game_changer": c.game_changer, "over_target_bracket": c.over_bracket,
            "popularity_rank": c.edhrec_rank}


def find_cards(run: Run, inputs: FindCards) -> ToolResult:
    about = (inputs.about or "").strip()
    chosen = list(dict.fromkeys(t.strip().lower() for t in inputs.tags or [] if t.strip()))
    if bool(about) == bool(chosen):
        raise ToolError("bad_input", "Give one of about or tags, not both.")
    filters = _filters(inputs)
    data, found, found_by = (_by_tags if chosen else _by_about)(run, chosen or about, filters)
    if run.colours is None:
        data["note"] = "The deck has no commander yet, so only colourless cards were searched."
    texts = {i: n for i, n in found.items() if any(c["name"] == n and "text" in c for c in data["cards"])}
    return ToolResult(data, texts=texts, found=found, found_by=found_by)


def _by_about(run: Run, about: str, filters: dict) -> tuple[dict, dict, dict]:
    """Every tag the lookup matches, the cards having the most of them, and the cards with the words."""
    tags = run.client.oracle_tags(about, TAGS_SHOWN)
    slugs = [t.slug for t in tags]
    cards: list[dict] = []
    found: dict[str, str] = {}
    found_by: dict[str, dict] = {}
    if slugs:
        for c in run.client.search({**filters, "oracle_tags": slugs, "rank_by_tags": True, "limit": PREVIEW}).cards:
            held = c.shared_tags or []
            cards.append(_card(c, "tags " + ", ".join(held), text=False))
            found[c.oracle_id], found_by[c.oracle_id] = c.name, {**filters, "oracle_tags": held}
    words = _text_words(about)
    for c in run.client.search({**filters, "text": words, "limit": PREVIEW}).cards if words else []:
        if c.oracle_id not in found:
            cards.append(_card(c, "words", text=False))
            found[c.oracle_id], found_by[c.oracle_id] = c.name, {**filters, "words": words}
    data = {"tags": [{"tag": t.slug, **({"about": t.description[:ABOUT_SHOWN]} if t.description else {}), "cards": t.cards}
                     for t in tags],
            "next": ("Choose the tags that fit and call find_cards with them as tags, to search all of them." if tags
                     else "No tag matches these words. Try the words cards use, or search_cards."),
            "cards": cards}
    return data, found, found_by


def _by_tags(run: Run, chosen: list[str], filters: dict) -> tuple[dict, dict, dict]:
    """Every card with one of the chosen tags: most of the rare ones first, then most played."""
    result = run.client.search({**filters, "oracle_tags": chosen, "rank_by_tags": True, "most_played_first": True,
                                "limit": TAGGED_SHOWN})
    cards, found, found_by = [], {}, {}
    for n, c in enumerate(result.cards):
        held = c.shared_tags or []
        cards.append(_card(c, "tags " + ", ".join(held), text=n < TAGGED_WITH_TEXT))
        found[c.oracle_id], found_by[c.oracle_id] = c.name, {**filters, "oracle_tags": held}
    data: dict[str, Any] = {"total": result.total, "cards": cards}
    if result.total > len(cards):
        data["more"] = (f"{result.total} cards in all. Narrow by job, card_type or mana value, or read any card with "
                        "get_cards.")
    return data, found, found_by


class FindSimilar(Inputs):
    card: str = Field(min_length=1, max_length=200, description="A card's name, in the deck or not.")
    job: str | None = Field(None, description=f"What the card does: {JOBS}.")
    card_type: str | None = Field(None, max_length=60, description="Words that must all be in the type line, e.g. Artifact Creature.")
    min_mana_value: float | None = Field(None, ge=0)
    max_mana_value: float | None = Field(None, ge=0)


def find_similar(run: Run, inputs: FindSimilar) -> ToolResult:
    [liked] = resolve_all(run, [inputs.card])
    name = run.index.names[liked]
    filters = _filters(inputs)
    result = run.client.search({**filters, "like_oracle_id": liked, "limit": SIMILAR_SHOWN})
    cards, found, found_by, texts = [], {}, {}, {}
    for n, c in enumerate(result.cards):
        text = n < SIMILAR_WITH_TEXT
        card = {k: v for k, v in _card(c, "", text=text).items() if k != "found_by"}   # "like" says it once
        cards.append({**card, "shares_tags": (c.shared_tags or [])[:SIMILAR_TAGS]})
        found[c.oracle_id], found_by[c.oracle_id] = c.name, {**filters, "like_card": name}
        if text:
            texts[c.oracle_id] = c.name
    data: dict[str, Any] = {"like": name, "its_tags": (result.like_tags or [])[:10], "total": result.total, "cards": cards}
    if result.total > len(cards):
        data["more"] = (f"{result.total} cards share a tag in all. Narrow by job, card_type or mana value, or call "
                        "find_cards with some of its_tags.")
    if run.colours is None:
        data["note"] = "The deck has no commander yet, so only colourless cards were searched."
    return ToolResult(data, texts=texts, found=found, found_by=found_by)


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
    Tool("find_cards",
         "Find real cards that are not in the deck by what they do. First call it with about: it gives every tag that "
         "matches, the cards having the most of them and cards with the words. Then call it with the tags that fit: it "
         "searches all of them, most of them first, with the text of the first 10. Legal cards in the deck's colours only.",
         FindCards, find_cards),
    Tool("find_similar",
         "Find real cards that are not in the deck and do what a named card does: those sharing the most of its rare "
         "tags first, with the tags they share and the text of the first 8. Legal cards in the deck's colours only.",
         FindSimilar, find_similar),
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
