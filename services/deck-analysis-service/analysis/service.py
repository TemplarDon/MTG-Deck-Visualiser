"""Wires the analysis modules together: load a deck, analyse it, store and serve the result.

The maths lives in the pure modules (deck, synergy, themes, bracket, power). This file only loads data
from the database, calls those modules in order, and stores or reads the result in analysis.deck_analysis. A stored result
is served only while it is current, see get_analysis.
"""

from __future__ import annotations

import hashlib
import logging
import threading
from datetime import datetime, timezone

from psycopg.types.json import Jsonb

from mtg_common.analysis_models import (
    AnalysedCard,
    AnalyseRequest,
    DeckAnalysis,
    DeckTheme,
    EngineReason,
    Group,
    ImageUris,
    KeywordDef,
    Role,
    Source1,
    Tag,
)

from analysis import ai_keywords, ai_tags, bracket, deck, deck_themes, power, strength, synergy, tagging, typal
from analysis import themes as themes_module
from analysis import rules as rules_module
from analysis.cards import load_deck_cards
from analysis.rules import Rules
from analysis.types import CardTag, DeckCard, DeckCombo

log = logging.getLogger("analysis.service")

NO_DATA_VERSION = "none"


def data_version(conn) -> str:
    """Same rule as carddb: first 12 hex chars of sha256 over "source=bulk_updated_at" lines, sorted by source."""
    rows = conn.execute(
        "SELECT source, bulk_updated_at FROM card.data_versions"
    ).fetchall()
    if not rows:
        return NO_DATA_VERSION
    rows = sorted(rows, key=lambda row: row[0].encode("utf-8"))
    lines = [f"{source}={bulk_updated_at or ''}" for source, bulk_updated_at in rows]
    digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    return digest[:12]


def matched_combos(conn, oracle_ids: list[str]) -> list[DeckCombo]:
    """Combos whose cards are all in oracle_ids, sorted by card count, then id. Only combos with one of the cards are
    looked at (by the oracle_id index), not all 137,000: 0.02 s in place of 0.35 s for a deck, and it runs on every
    search, suggestion and what-if."""
    if not oracle_ids:
        return []
    ids = list(oracle_ids)
    rows = conn.execute(
        """
        SELECT c.id, c.card_count, c.bracket_tag, c.produces, c.description, c.mana_needed,
               array_agg(cc.oracle_id ORDER BY cc.oracle_id) AS card_ids
        FROM card.combos c
        JOIN card.combo_cards cc ON cc.combo_id = c.id
        WHERE c.id IN (SELECT combo_id FROM card.combo_cards WHERE oracle_id = ANY(%s))
        GROUP BY c.id
        HAVING count(*) FILTER (WHERE cc.oracle_id = ANY(%s)) = count(*)
        ORDER BY c.card_count, c.id
        """,
        (ids, ids),
    ).fetchall()
    return [
        DeckCombo(
            id=combo_id,
            card_count=card_count,
            oracle_ids=tuple(card_ids),
            produces=tuple(produces or ()),
            bracket_tag=bracket_tag,
            description=description,
            mana_needed=mana_needed,
        )
        for combo_id, card_count, bracket_tag, produces, description, mana_needed, card_ids in rows
    ]


def analyse(conn, request: AnalyseRequest, rules: Rules, weights: dict) -> DeckAnalysis:
    """Analyse one deck version, store the result (replacing any earlier one) and return it."""
    analysis, inputs = compute(conn, request, rules, weights)
    store(conn, analysis, inputs)
    return analysis


def compute(conn, request: AnalyseRequest, rules: Rules, weights: dict) -> tuple[DeckAnalysis, dict]:
    """The analysis of one deck version, without storing it. Reads only. Returns (analysis, inputs to store)."""
    cards = load_deck_cards(
        conn, [(c.oracle_id, c.qty, c.board.value) for c in request.cards], rules
    )
    reasons = cards.reasons
    theme_rules = rules_module.load_theme_rules()
    rules, typal_themes = typal.apply(cards, rules, theme_rules["typal"])
    ai_rows = ai_keywords.load(conn)
    rules, ai_themes = ai_keywords.apply(cards, rules, ai_rows)
    deck_ids = [c.oracle_id for c in deck.deck_cards(cards)]
    combos = matched_combos(conn, deck_ids)

    edge_list = strength.annotate(cards, synergy.edges(cards, rules), rules, combos)
    links = synergy.link_counts(cards, edge_list)
    scores = synergy.scores(links, cards, edge_list)

    bracket_result = bracket.estimate(cards, combos, request.intent, request.settings)
    badge_map = bracket.badges(cards, combos)
    power_result = power.score(cards, combos, bracket_result.estimate, weights)

    stats = deck.stats(cards)
    analysis = DeckAnalysis(
        deck_version_id=request.deck_version_id,
        rules_version=rules.version,
        data_version=data_version(conn),
        computed_at=datetime.now(timezone.utc),
        keywords=[keyword_def(k) for k in rules.keywords],
        cards=[analysed_card(c, links, scores, badge_map, reasons.get(c.oracle_id, {})) for c in cards],
        stats=stats,
        edges=edge_list,
        keyword_map=synergy.keyword_map(cards, rules),
        themes=themes_module.themes(cards, rules),
        health=deck.health(cards, stats),
        deck_themes=[DeckTheme(**t) for t in deck_themes.deck_themes(
            cards, {**theme_rules, "themes": theme_rules["themes"] + typal_themes + ai_themes})],
        bracket=bracket_result,
        power=power_result,
    )
    inputs = {
        "extra_turn_threshold": request.settings.extra_turn_threshold,
        "ai_pending": cards.ai_pending,
        "ai_answered_at": ai_tags.latest_answer_stamp(
            conn, [c.oracle_id for c in cards], _prompt_version()),
        "ai_keywords": ai_keywords.digest(ai_rows),
    }
    return analysis, inputs


def keyword_def(keyword) -> KeywordDef:
    """The API shape of one keyword from config/rules/keywords.yaml."""
    return KeywordDef(
        id=keyword.id,
        name=keyword.name,
        abbr=keyword.abbr,
        color=keyword.color,
        engine=keyword.engine,
        definition=keyword.definition,
        enabler_description=getattr(keyword, "enabler_description", None),
        payoff_description=getattr(keyword, "payoff_description", None),
        ai_generated=keyword.ai_generated,
    )


def analysed_card(card: DeckCard, links: dict[str, int], scores: dict[str, int],
                  badge_map: dict, reasons: dict | None = None) -> AnalysedCard:
    """One card in the analysis result. Maybe-board cards are included too.

    reasons: {(keyword, role): reason} for the card's AI-added tags.
    A maybe-board card has no links or score, even when the same card is also in the deck.
    """
    check = strength.engine_check(card)
    return AnalysedCard(
        oracle_id=card.oracle_id,
        name=card.name,
        qty=card.qty,
        board=card.board,
        type_line=card.type_line,
        mana_cost=card.mana_cost or None,
        cmc=card.cmc,
        color_identity=card.color_identity,
        image_uris=ImageUris.model_validate(card.image_uris) if card.image_uris else None,
        game_changer=card.game_changer,
        group=Group(deck.card_group(card)),
        tags=[tag_model(t, (reasons or {}).get((t.keyword, t.role))) for t in card.tags],
        links=links.get(card.oracle_id, 0) if card.in_deck else 0,
        score=scores.get(card.oracle_id, 0) if card.in_deck else 0,
        engine=check.engine,
        engine_reason=EngineReason(decided_by=check.source, label=check.label, match=check.match),
        badges=badge_map.get(card.oracle_id, []),
    )


def tag_model(tag: CardTag, reason: str | None = None) -> Tag:
    """A CardTag from the analysis modules as the API Tag model. The reason is kept only for AI tags."""
    return Tag(
        keyword=tag.keyword,
        role=Role(tag.role),
        source=Source1(tag.source),
        reason=reason if tag.source == "ai" else None,
    )


def store(conn, analysis: DeckAnalysis, inputs: dict) -> None:
    """Upsert the result for its deck version and commit."""
    conn.execute(
        """
        INSERT INTO analysis.deck_analysis (deck_version_id, rules_version, data_version, result, computed_at, analysis_version, inputs)
        VALUES (%s, %s, %s, %s, %s, %s, %s)
        ON CONFLICT (deck_version_id) DO UPDATE SET
          rules_version = EXCLUDED.rules_version,
          data_version = EXCLUDED.data_version,
          result = EXCLUDED.result,
          computed_at = EXCLUDED.computed_at,
          analysis_version = EXCLUDED.analysis_version,
          inputs = EXCLUDED.inputs
        """,
        (
            analysis.deck_version_id,
            analysis.rules_version,
            analysis.data_version,
            Jsonb(analysis.model_dump(mode="json")),
            analysis.computed_at,
            rules_module.analysis_version(),
            Jsonb(inputs),
        ),
    )
    conn.commit()


def get_analysis(conn, deck_version_id: int, extra_turn_threshold: int | None = None) -> DeckAnalysis | None:
    """The stored analysis for a deck version, or None when there is none or it is out of date.

    Out of date means: made with another analysis version (rules files, card prompt or code), with
    another extra turn threshold (checked when the caller gives one), before the AI had answered
    for a card that it has answered for now, before the newest card pass answer for the deck's cards
    (a forced re-check saves a new one), or with other enabled AI keywords than it was made with.
    """
    row = conn.execute(
        "SELECT result, analysis_version, inputs FROM analysis.deck_analysis WHERE deck_version_id = %s",
        (deck_version_id,),
    ).fetchone()
    if row is None:
        return None
    result, version, inputs = row
    if version != rules_module.analysis_version():
        return None
    if extra_turn_threshold is not None and inputs.get("extra_turn_threshold") != extra_turn_threshold:
        return None
    if _ai_answered(conn, inputs.get("ai_pending") or []):
        return None
    oracle_ids = [card["oracle_id"] for card in result.get("cards") or []]
    if inputs.get("ai_answered_at") != ai_tags.latest_answer_stamp(conn, oracle_ids, _prompt_version()):
        return None
    if inputs.get("ai_keywords", ai_keywords.digest([])) != ai_keywords.digest(ai_keywords.load(conn)):
        return None
    return DeckAnalysis.model_validate(result)


def _ai_answered(conn, oracle_ids: list[str]) -> bool:
    """True when the AI now has a current answer for any of these cards."""
    if not oracle_ids:
        return False
    cards = conn.execute(
        "SELECT oracle_id, oracle_text FROM card.cards WHERE oracle_id = ANY(%s)", (oracle_ids,)
    ).fetchall()
    return bool(ai_tags.load_ai_results(conn, cards, _prompt_version()))


def _prompt_version() -> str:
    return ai_tags.current_prompt_version(rules_module.rules_dir())


_tags_lock = threading.Lock()


def ensure_tags(conn, rules: Rules) -> None:
    """Rebuild the baseline tags when they were made with other rules (or not at all).

    The lock stops the startup thread and a request from rebuilding at the same time.
    """
    with _tags_lock:
        if tagging.current_rules_version(conn) == rules.version:
            return
        result = tagging.rebuild(conn, rules)
        conn.commit()
    log.info("tags rebuilt: %s", result)


def deck_cards_from_result(analysis: DeckAnalysis) -> list[DeckCard]:
    """Rebuild the DeckCard inputs the synergy functions need, from a stored result (no database)."""
    out: list[DeckCard] = []
    for card in analysis.cards:
        out.append(DeckCard(
            oracle_id=card.oracle_id,
            name=card.name,
            qty=card.qty,
            board=card.board.value,
            type_line=card.type_line,
            cmc=card.cmc,
            mana_cost=card.mana_cost or "",
            color_identity=list(card.color_identity),
            game_changer=card.game_changer,
            image_uris=card.image_uris.model_dump() if card.image_uris else None,
            tags=[CardTag(t.keyword, t.role.value, t.source.value) for t in card.tags],
        ))
    return out
