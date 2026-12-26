"""Creature type synergy. Keywords here are made per deck from the Scryfall "typal-<type>" Oracle Tags,
so nobody lists the types by hand. Settings are the `typal` section of config/rules/themes.yaml."""

from __future__ import annotations

import dataclasses
import re

from analysis.rules import KeywordRule, Rules
from analysis.types import ENABLER, ORACLE_TAG, PAYOFF, CardTag, DeckCard

PREFIX = "typal-"
KEYWORD_PREFIX = "typal_"


def _subtypes(card: DeckCard) -> str:
    """The creature types of every face, space-padded so " Time Lord " can be looked for."""
    words: list[str] = []
    for face in card.type_line.split(" // "):
        kinds, _, subtypes = face.partition("—")
        if "Creature" in kinds or "Kindred" in kinds:
            words += subtypes.split()
    return f" {' '.join(words)} "


def _member(card: DeckCard, creature: str) -> str | None:
    """How the card supplies the type: "type" (it is one), "regex" (it makes one), or None."""
    subtypes = _subtypes(card)
    text = card.oracle_text.lower()
    if f" {creature} " in subtypes or re.search(r"\bchangeling\b|is every creature type", text):
        return "type"
    if re.search(rf"\bcreates?\b[^.\n]*\b{re.escape(creature.lower())}\b[^.\n]*\btokens?\b", text):
        return "regex"
    return None


def _is_creature(card: DeckCard) -> bool:
    return any("Creature" in face.split() for face in card.type_line.split(" // "))


def _creature(keyword: str) -> str:
    return keyword.removeprefix(KEYWORD_PREFIX).replace("_", " ").title()


def _tag(card: DeckCard, keyword: str) -> None:
    """Add the card's tags for one creature type keyword."""
    if PREFIX + keyword.removeprefix(KEYWORD_PREFIX).replace("_", "-") in card.oracle_tags:
        card.tags.append(CardTag(keyword, PAYOFF, ORACLE_TAG))
    source = _member(card, _creature(keyword))
    if source:
        card.tags.append(CardTag(keyword, ENABLER, source))


def tag_candidates(cards: list[DeckCard], keywords: list[str]) -> None:
    """Tag cards outside the deck with the creature type keywords apply() made for it."""
    for keyword in keywords:
        for card in cards:
            _tag(card, keyword)


def apply(cards: list[DeckCard], rules: Rules, config: dict) -> tuple[Rules, list[dict]]:
    """Add the deck's creature type tags to `cards`. Returns the rules with their keywords and relations,
    and a deck theme for each type that is at least `min_creature_share` of the deck's creatures. A type
    counts when a deck card pays it off and another supplies it. Types under the share keep their links."""
    ignore = set(config["ignore"])
    creatures = [c for c in cards if c.in_deck and not c.is_land and _is_creature(c)]
    slugs = {s.removeprefix(PREFIX) for c in cards if c.in_deck for s in c.oracle_tags if s.startswith(PREFIX)}
    keywords, themes, added = [], [], []
    for slug in sorted(slugs):
        if slug in ignore or slug.startswith("non-"):
            continue
        keyword = KEYWORD_PREFIX + slug.replace("-", "_")
        creature = _creature(keyword)
        payoffs = {c.oracle_id for c in cards if c.in_deck and PREFIX + slug in c.oracle_tags}
        members = {c.oracle_id for c in cards if c.in_deck and _member(c, creature)}
        if not any(m != p for p in payoffs for m in members):
            continue
        for card in cards:
            _tag(card, keyword)
        added.append(keyword)
        name = f"{creature} typal"
        # Changelings count as members, but token makers do not: only creatures of the type count.
        share = sum(1 for c in creatures if _member(c, creature) == "type") / len(creatures) if creatures else 0
        keywords.append(KeywordRule(
            id=keyword, name=name, abbr=creature[:2], color=config["color"], engine=True,
            definition=f"Cards that care about {creature} creatures, and the {creature}s they care about.",
            enabler_description=f"Is a {creature}, or makes {creature} tokens.",
            payoff_description=f"Rewards you for having {creature}s.",
            enabler_patterns=[], payoff_patterns=[], oracle_tags=[PREFIX + slug], oracle_tag_role=PAYOFF,
            exclude_types=[], group="Creature types",
        ))
        # Under the share the keyword, its tags and links stay, but the type is no deck theme.
        if share >= config["min_creature_share"]:
            themes.append({"name": name, "keywords": [keyword]})
    if not added:
        return rules, []
    weights = {frozenset((k,)): config["relation_weight"] for k in added}
    return dataclasses.replace(
        rules,
        keywords=rules.keywords + keywords,
        relations=rules.relations + [(k, k) for k in added],
        relation_weights={**rules.relation_weights, **weights},
        payoff_links=rules.payoff_links | set(added),
    ), themes
