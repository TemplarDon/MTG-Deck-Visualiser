"""Card search for one deck: legal cards in its colours that it does not have, filtered, best fit first.

Uses the loading, tagging and ranking of the Engine suggestions (suggest.py), so a search and the Suggestions page
agree. Nothing is stored and no AI is called.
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
    ready = prepared(conn, analysis, rules)
    theme = theme_keywords(request.theme, ready) if request.theme else None
    found = [c for c in ready.candidates if matches(c, request, theme, config)]
    listings = ready.listings
    ranked = suggest.score_candidates(found, listings, ready.themes, ready.theme_config, config)
    if request.most_played_first:
        ranked.sort(key=lambda s: listings[s.card.oracle_id].edhrec_rank or float("inf"))
    settings = AnalysisSettings(
        extra_turn_threshold=request.extra_turn_threshold or suggest.DEFAULT_EXTRA_TURN_THRESHOLD)
    allowed = suggest.bracket_guard(conn, ready.deck, combos, request.target_bracket, settings)
    return CardSearchResult(total=len(ranked), cards=[FoundCard(
        oracle_id=s.card.oracle_id, name=s.card.name, type_line=s.card.type_line, oracle_text=s.card.oracle_text,
        mana_cost=s.card.mana_cost or None, cmc=s.card.cmc, game_changer=s.card.game_changer,
        over_bracket=not allowed(s.card), themes=s.themes, edhrec_rank=listings[s.card.oracle_id].edhrec_rank,
        price_usd=listings[s.card.oracle_id].price_usd) for s in ranked[:request.limit or 15]])
