"""Card search for one deck: legal cards in its colours that it does not have, filtered, best fit first.

Uses the loading, tagging and ranking of the Engine suggestions (suggest.py), so a search and the Suggestions page
agree. With like_oracle_id, the cards sharing the most rare oracle tags with that card come first; with rank_by_tags,
the cards having the most rare ones of the listed tags. Nothing is stored and no AI is called.
"""

from __future__ import annotations

import threading
import time

from mtg_common.analysis_models import AnalysisSettings, CardSearchRequest, CardSearchResult, DeckAnalysis, FoundCard

from analysis import oracle_tags
from analysis import rules as rules_module
from analysis import service, suggest
from analysis.rules import Rules
from analysis.types import DeckCard

SHARED_TAGS_SHOWN = 5
KEEP_SECONDS = 120   # a chat answer searches several times, and Balance asks again on each visit; tagging every candidate again each time is slow


class SearchError(ValueError):
    """A filter names something that does not exist. The message lists what does."""


_last: tuple[tuple, float, suggest.Prepared] | None = None
_lock = threading.Lock()


def prepared(conn, analysis: DeckAnalysis, rules: Rules) -> suggest.Prepared:
    """The deck and its candidates. The last deck asked about is kept for a short while."""
    global _last
    key = (analysis.deck_version_id, analysis.computed_at, rules.version, service.data_version(conn))
    with _lock:
        if _last is None or _last[0] != key or time.monotonic() - _last[1] > KEEP_SECONDS:
            ready = suggest.prepare(conn, suggest.deck_inputs(analysis), rules)
            _last = (key, time.monotonic(), ready)
        return _last[2]


def theme_keywords(name: str, ready: suggest.Prepared) -> set[str]:
    """The keyword ids of a theme or keyword, by its name. Themes win when both have the name."""
    wanted = name.strip().lower()
    themes = {t["name"].lower(): set(t["keywords"]) for t in ready.theme_config["themes"]}
    keywords = {k.name.lower(): {k.id} for k in ready.rules.keywords}
    found = themes.get(wanted) or keywords.get(wanted)
    if found is None:
        raise SearchError("No theme has that name. Themes: " + ", ".join(t["name"] for t in ready.theme_config["themes"]) + ".")
    return found


def like(conn, oracle_id: str) -> dict[str, float]:
    """slug -> weight, for the tags of the card to find cards like."""
    card = oracle_tags.of_card(conn, oracle_id)
    if card is None:
        raise SearchError("No card has that oracle_id.")
    name, slugs = card
    weights = oracle_tags.weights(conn)
    found = {s: weights[s] for s in slugs if s in weights}
    if not found:
        raise SearchError(f"{name} has no oracle tags to compare. Search by its rules text or by tags instead.")
    return found


def listed(conn, slugs: list[str]) -> dict[str, float]:
    """slug -> weight, for the tags a search ranks by. A skipped tag still matches and weighs nothing."""
    weights = oracle_tags.weights(conn)
    return {s: weights.get(s, 0.0) for s in slugs}


def shared(card: DeckCard, tags: dict[str, float]) -> float:
    """How alike the card is to the one the tags are of. Rounded, so the same cards always tie the same way."""
    return round(sum(tags.get(t, 0.0) for t in card.oracle_tags), 6)


def matches(card: DeckCard, request: CardSearchRequest, theme: set[str] | None, config: dict) -> bool:
    if request.min_mana_value is not None and card.cmc < request.min_mana_value:
        return False
    if request.max_mana_value is not None and card.cmc > request.max_mana_value:
        return False
    if request.card_type and not all(w in card.type_line.lower() for w in request.card_type.lower().split()):
        return False
    if request.text:
        text = f"{card.name}\n{card.oracle_text}".lower()
        if not all(w in text for w in request.text.lower().split()):
            return False
    if request.oracle_tags and not set(request.oracle_tags) & card.oracle_tags:
        return False
    if theme is not None and not theme & card.keywords():
        return False
    return request.job is None or request.job in suggest.categories_of(card, config)


def search(conn, analysis: DeckAnalysis, combos: list, request: CardSearchRequest, rules: Rules) -> CardSearchResult:
    config = rules_module.load_suggestion_rules()
    jobs = [c["id"] for c in config["categories"]]
    if request.job is not None and request.job not in jobs:
        raise SearchError("No job has that id. Jobs: " + ", ".join(jobs) + ".")
    if request.oracle_tags and (problem := oracle_tags.unknown(conn, request.oracle_tags)):
        raise SearchError(problem)
    if request.rank_by_tags and not request.oracle_tags:
        raise SearchError("rank_by_tags needs oracle_tags.")
    liked = like(conn, request.like_oracle_id) if request.like_oracle_id else None
    weighed = liked if liked is not None else listed(conn, request.oracle_tags) if request.rank_by_tags else None
    ready = prepared(conn, analysis, rules)
    theme = theme_keywords(request.theme, ready) if request.theme else None
    found = [c for c in ready.candidates if matches(c, request, theme, config)]
    if liked is not None:
        found = [c for c in found if c.oracle_id != request.like_oracle_id and shared(c, liked) > 0]
    listings = ready.listings
    ranked = suggest.score_candidates(found, listings, ready.themes, ready.theme_config, config)
    if request.most_played_first:
        ranked.sort(key=lambda s: listings[s.card.oracle_id].edhrec_rank or float("inf"))
    if weighed is not None:
        ranked.sort(key=lambda s: -shared(s.card, weighed))
    settings = AnalysisSettings(
        extra_turn_threshold=request.extra_turn_threshold or suggest.DEFAULT_EXTRA_TURN_THRESHOLD)
    allowed = suggest.bracket_guard(conn, ready.deck, combos, request.target_bracket, settings)
    like_tags = None if liked is None else sorted(liked, key=lambda t: (-liked[t], t))
    return CardSearchResult(total=len(ranked), like_tags=like_tags, cards=[FoundCard(
        oracle_id=s.card.oracle_id, name=s.card.name, type_line=s.card.type_line, oracle_text=s.card.oracle_text,
        mana_cost=s.card.mana_cost or None, cmc=s.card.cmc, game_changer=s.card.game_changer,
        over_bracket=not allowed(s.card), themes=s.themes, edhrec_rank=listings[s.card.oracle_id].edhrec_rank,
        price_usd=listings[s.card.oracle_id].price_usd,
        shared_tags=None if weighed is None else sorted(s.card.oracle_tags & weighed.keys(), key=lambda t: (-weighed[t], t))[:SHARED_TAGS_SHOWN])
        for s in ranked[:request.limit or 15]])
