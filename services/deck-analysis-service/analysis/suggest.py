"""Engine card suggestions: where the deck's payoffs and enablers are out of balance, and cards for the missing side.

A gap belongs to a keyword that pays off. Its enablers are the cards that enable the keywords it is related to
in keywords.yaml. Candidates get their roles the same way deck cards do (Scryfall Oracle Tags and rules text),
and are ranked by how much they support the deck's themes, times popularity. The same ranking fills the categories
(creatures, removal, lands and so on), so a card that does its job and plays into the deck comes first. Settings: config/rules/suggestions.yaml.
The functions above the database section are pure; engine_suggestions() reads the database. Nothing is stored and no AI is used.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace

from mtg_common.analysis_models import (
    AnalysisSettings,
    CutCard,
    DeckAnalysis,
    DeckTheme,
    EngineGap,
    EngineSuggestions,
    ImageUris,
    Intent,
    SuggestedCard,
    SuggestionCategory,
    SynergyEdge,
)

from analysis import ai_keywords, bracket, cuts, deck_themes, strength, synergy, typal
from analysis import rules as rules_module
from analysis.cards import load_deck_cards
from analysis.deck import deck_cards
from analysis.rules import KeywordRule, Rules
from analysis.types import ENABLER, PAYOFF, DeckCard, DeckCombo

TYPE = "type"
DEFAULT_EXTRA_TURN_THRESHOLD = 2  # the app's default setting, when the caller gives none


@dataclass(frozen=True)
class Pairing:
    """A keyword of a main theme that can be paid off, and the keywords whose enablers feed it."""

    keyword: KeywordRule
    theme: str
    feeders: frozenset[str]


@dataclass(frozen=True)
class Gap:
    keyword: str
    name: str
    theme: str
    missing: str                     # ENABLER | PAYOFF
    payoff_ids: tuple[str, ...]
    enabler_ids: tuple[str, ...]
    feeders: frozenset[str]          # the keywords whose enablers feed it
    balance: float                   # how much of the missing side the deck has: near 1 is a small gap, near 0 a big one


@dataclass(frozen=True)
class Listing:
    """What the card data says about a candidate besides its rules."""

    edhrec_rank: int | None = None
    price_usd: float | None = None


def main_themes(themes: list[dict], config: dict) -> list[dict]:
    """The deck's main themes, biggest first (deck_themes already sorts them)."""
    return [t for i, t in enumerate(themes)
            if i < config["min_main_themes"] or t["percent"] >= config["main_theme_percent"]]


def _can_pay_off(keyword: KeywordRule) -> bool:
    """Whether any card can be tagged as paying the keyword off. AI-made ones always have both sides."""
    return bool(keyword.ai_generated or keyword.payoff_patterns or keyword.payoff_oracle_tags
                or (keyword.oracle_tags and keyword.oracle_tag_role == PAYOFF)
                or (keyword.types and keyword.types_role == PAYOFF))


def feeders(keyword: KeywordRule, rules: Rules, min_weight: int) -> frozenset[str]:
    """The keywords whose enablers feed this one. Keywords made for one deck (AI-made, creature types) only
    feed themselves: their other links are loose."""
    made = {k.id for k in rules.keywords if k.ai_generated or k.id.startswith(typal.KEYWORD_PREFIX)}
    if keyword.id in made:
        return frozenset((keyword.id,))
    linked = {b if a == keyword.id else a for a, b in rules.relations if keyword.id in (a, b)}
    own = {keyword.id} & rules.payoff_links  # an own-keyword payoff link counts whatever its weight
    return frozenset(own) | frozenset(k for k in linked - made if rules.relation_weight(keyword.id, k) >= min_weight)


def pays_off(card: DeckCard, keyword: str, config: dict) -> bool:
    if set(config["ignore_payoffs"].get(keyword, ())) & card.keywords():
        return False
    return any(t.keyword == keyword and t.role == PAYOFF for t in card.tags)


def enables(card: DeckCard, keywords: frozenset[str], by_type: bool = True) -> bool:
    return any(t.keyword in keywords and t.role == ENABLER and (by_type or t.source != TYPE) for t in card.tags)


def pairings(rules: Rules, theme_config: dict, themes: list[dict], config: dict) -> list[Pairing]:
    """The payoff keywords of the deck's main themes, in rules order."""
    names = {t["name"] for t in main_themes(themes, config)}
    theme_of = {k: t["name"] for t in theme_config["themes"] for k in t["keywords"] if t["name"] in names}
    return [Pairing(k, theme_of[k.id], feeders(k, rules, config["min_link_weight"]))
            for k in rules.keywords if k.id in theme_of and _can_pay_off(k)]


def find_gaps(cards: list[DeckCard], rules: Rules, theme_config: dict, themes: list[dict], config: dict) -> list[Gap]:
    """The gaps in the deck's main themes: biggest theme first, then the most lopsided."""
    percent = {t["name"]: t["percent"] for t in themes}
    spells = [c for c in deck_cards(cards) if not c.is_land]
    need, spare = config["short_of_enablers"], config["short_of_payoffs"]
    found = []
    for pairing in pairings(rules, theme_config, themes, config):
        keyword, theme, feeding = pairing.keyword, pairing.theme, pairing.feeders
        payoffs = [c.oracle_id for c in spells if pays_off(c, keyword.id, config)]
        enablers = [c.oracle_id for c in spells if enables(c, feeding)]
        # Every instant enables "spells" by its type alone, which does not make a deck want spell payoffs.
        chosen = [c.oracle_id for c in spells if enables(c, feeding, by_type=False)]
        if len(payoffs) >= need["min_payoffs"] and len(enablers) < len(payoffs) * need["enablers_per_payoff"]:
            missing, have = ENABLER, enablers
            size = len(payoffs) * need["enablers_per_payoff"] / max(1, len(enablers))
        elif len(chosen) >= spare["min_enablers"] and len(chosen) > len(payoffs) * spare["enablers_per_payoff"]:
            missing, have = PAYOFF, chosen
            size = len(chosen) / (max(1, len(payoffs)) * spare["enablers_per_payoff"])
        else:
            continue
        found.append((-percent[theme], -size, keyword.id,
                      Gap(keyword.id, keyword.name, theme, missing, tuple(payoffs), tuple(have), feeding, 1 / size)))
    return [gap for *_, gap in sorted(found, key=lambda row: row[:3])]


def fills(card: DeckCard, gap: Gap, config: dict) -> list[str]:
    """The keyword ids with which the card supplies the gap's missing side; empty when it does not."""
    if gap.missing == PAYOFF:
        return [gap.keyword] if pays_off(card, gap.keyword, config) else []
    return sorted({t.keyword for t in card.tags if t.keyword in gap.feeders and t.role == ENABLER})


def theme_support(card: DeckCard, themes: list[dict], theme_config: dict) -> dict[str, float]:
    """Theme name -> how much the card supports it: the theme's share of the deck x the card's role
    (a payoff counts in full, an enabler and a card type less, as in the theme percentages)."""
    percent = {t["name"]: t["percent"] for t in themes}
    points, best = theme_config["points"], {}
    held = card.keywords()
    for theme in theme_config["themes"]:
        if theme["name"] not in percent or not held & set(theme["keywords"]):
            continue
        top = max(deck_themes.points_for(t, points) for t in card.tags if t.keyword in theme["keywords"])
        best[theme["name"]] = percent[theme["name"]] * top / points["payoff"]
    return best


def popularity(rank: int | None, worst: int) -> float:
    """1 for the most played card, falling to 0 for the least played or unranked, on a log scale."""
    if not rank or worst <= 1:
        return 0.0
    return max(0.0, 1 - math.log(rank) / math.log(worst))


def score(support: dict[str, float], rank: int | None, worst: int, config: dict) -> float:
    return sum(support.values()) * (config["popularity_floor"] + popularity(rank, worst))


@dataclass
class Suggestion:
    """A candidate with what ranks it."""

    card: DeckCard
    score: float
    themes: list[str]          # the main themes it supports, biggest first
    keywords: list[str]        # why it is listed


def score_candidates(candidates: list[DeckCard], listings: dict[str, Listing], themes: list[dict],
                     theme_config: dict, config: dict) -> list[Suggestion]:
    """Every candidate, best first. Those that support no theme score 0 and follow by popularity."""
    worst = max((x.edhrec_rank or 0 for x in listings.values()), default=0)
    mains = [t["name"] for t in main_themes(themes, config)]
    main_keywords = {k for t in theme_config["themes"] if t["name"] in mains for k in t["keywords"]}
    out = []
    for card in candidates:
        support = theme_support(card, themes, theme_config)
        out.append(Suggestion(card, score(support, listings[card.oracle_id].edhrec_rank, worst, config),
                              [m for m in mains if m in support], sorted(card.keywords() & main_keywords)))
    return sorted(out, key=lambda s: (-s.score, listings[s.card.oracle_id].edhrec_rank or worst + 1, s.card.name))


def rank_gaps(gaps: list[Gap], scored: list[Suggestion], config: dict, allowed) -> list[tuple[Gap, list[Suggestion]]]:
    """The best cards for each gap that any card fills. A card is listed once, under the first gap it fills.
    `allowed(card)` has the last word. Lands are left to their category."""
    used: set[str] = set()
    out = []
    for gap in gaps:
        chosen = []
        for item in scored:
            if len(chosen) == config["cards_per_gap"]:
                break
            if item.card.is_land or item.card.oracle_id in used:
                continue
            keywords = fills(item.card, gap, config)
            if keywords and allowed(item.card):
                chosen.append(replace(item, keywords=keywords))
                used.add(item.card.oracle_id)
        if chosen:
            out.append((gap, chosen))
        if len(out) == config["max_gaps"]:
            break
    return out


def categories_of(card: DeckCard, config: dict) -> list[str]:
    """The ids of every category the card is in, by its front face's types and the jobs it does."""
    types = set(card.type_line.split(" // ")[0].split())
    jobs = {t.keyword for t in card.tags if t.role == ENABLER}
    return [c["id"] for c in config["categories"] if types & set(c.get("types", ())) or jobs & set(c.get("keywords", ()))]


def rank_categories(scored: list[Suggestion], config: dict, allowed) -> list[tuple[dict, list[Suggestion]]]:
    """The best cards in each category: those that support a main theme first, then plain ones if there is room.
    Empty categories are left out."""
    limit = config["cards_per_category"]
    lists: dict[str, list[Suggestion]] = {c["id"]: [] for c in config["categories"]}
    for item in sorted(scored, key=lambda s: not s.themes):  # keeps the score order within each half
        open_lists = [lists[c] for c in categories_of(item.card, config) if len(lists[c]) < limit]
        if open_lists and allowed(item.card):
            for chosen in open_lists:
                chosen.append(item)
    return [(c, lists[c["id"]]) for c in config["categories"] if lists[c["id"]]]


def keep_values(cards: list[DeckCard], edges: list[SynergyEdge], ranks: dict[str, int | None], worst: int,
                themes: list[dict], theme_config: dict, config: dict) -> dict[str, float]:
    """oracle_id -> how much a deck card is worth keeping: the same score as a suggestion with its job counted
    as a theme, plus how well it works with the rest of the deck and with the commander."""
    counts = job_counts(cards, config)
    synergies = synergy.scores(synergy.link_counts(cards, edges), cards, edges)
    partners = strength.partner_strengths(edges)
    commanders = [c.oracle_id for c in cards if c.board == "commander"]
    jobs = {k for c in config["categories"] for k in c.get("keywords", ())}
    out = {}
    for card in cards:
        support = theme_support(card, themes, theme_config)
        done = {t.keyword for t in card.tags if t.keyword in jobs and t.role == ENABLER}
        if done:
            support["(job)"] = config["job_support"] * max(job_need(job, counts, config) for job in done)
        with_commander = max((partners.get(c, {}).get(card.oracle_id, 0) for c in commanders), default=0)
        out[card.oracle_id] = (score(support, ranks.get(card.oracle_id), worst, config)
                               + config["synergy_support"] * synergies.get(card.oracle_id, 0) / 100
                               + config["commander_support"] * with_commander / 100)
    return out


def job_minimums(config: dict) -> dict[str, int]:
    """Job -> the fewest cards a deck wants doing it: the health check minimums, plus those in suggestions.yaml."""
    health = rules_module.load_thresholds()["health"]
    return {**{job: health[f"{job}_min"] for job in ("ramp", "draw", "removal")}, **config["job_minimums"]}


def job_counts(cards: list[DeckCard], config: dict) -> dict[str, int]:
    """Job -> how many of the deck's non-land cards do it, for the jobs with a minimum."""
    spells = [c for c in deck_cards(cards) if not c.is_land]
    return {job: sum(job in c.keywords() for c in spells) for job in job_minimums(config)}


def job_need(job: str, counts: dict[str, int], config: dict) -> float:
    """How much more (or less) than usual a job is worth: most at the minimum, usual at twice it, less beyond."""
    if job not in counts:
        return 1.0
    low, high = config["job_need_range"]
    return min(high, max(low, 2 * job_minimums(config)[job] / max(1, counts[job])))


def gap_factors(gaps: list[Gap], config: dict) -> dict[str, float]:
    """oracle_id -> what a deck card's worth is multiplied by for the gaps it is in. On the oversupplied side it falls
    with the size of the gap, to config["oversupplied_factor"] at most. On the missing side it rises by that factor in
    full, however small the gap: the page asks for more of those cards, so it should not offer them to cut."""
    most = config["oversupplied_factor"]
    over: dict[str, float] = {}
    short: set[str] = set()
    for gap in gaps:
        plenty, few = (gap.enabler_ids, gap.payoff_ids) if gap.missing == PAYOFF else (gap.payoff_ids, gap.enabler_ids)
        short.update(few)
        for i in plenty:
            over[i] = min(max(most, gap.balance), over.get(i, 1.0))
    return {i: over.get(i, 1.0) / (most if i in short else 1.0) for i in over.keys() | short}


def side_words(keyword: str, name: str, config: dict) -> tuple[str, str]:
    """What to call the cards that feed a keyword and the cards that pay it off, in plain words."""
    if words := config["gap_words"].get(keyword):
        return words["feeds"], words["pays"]
    if keyword.startswith(typal.KEYWORD_PREFIX):
        kind = name.removesuffix(" typal")
        return f"{kind} cards", f"cards that reward {kind} cards"
    return f'cards that feed "{name}"', f'payoffs for "{name}"'


def row_title(keyword: KeywordRule, config: dict) -> str:
    """What to call both sides of a keyword together."""
    words = config["gap_words"].get(keyword.id)
    return words["title"] if words else keyword.name


def gap_words(gap: Gap, config: dict) -> tuple[str, str]:
    return side_words(gap.keyword, gap.name, config)


def cut_reason(card: DeckCard, supported: list[str], gaps: list[Gap], over_bracket: int | None,
               counts: dict[str, int], config: dict) -> str:
    """Why a deck card is on offer to cut, in a sentence or two."""
    if not card.legal_commander:
        return "It is not legal in Commander."
    if over_bracket:
        return f"It pushes the deck above Bracket {over_bracket}."
    if not supported:
        text = "It supports none of the main themes."
    elif len(supported) < 3:
        text = f"It only supports {' and '.join(supported)}."
    else:
        text = "Other cards support the main themes more."
    minimums = job_minimums(config)
    for job, words in config["job_words"].items():
        if job in card.keywords() and counts[job] > minimums[job]:
            return f"{text} The deck has {counts[job]} {words}; about {minimums[job]} is the minimum."
    for gap in gaps:
        feeds, pays = gap_words(gap, config)
        ids, words = (gap.enabler_ids, feeds) if gap.missing == PAYOFF else (gap.payoff_ids, pays)
        if card.oracle_id in ids and gap.balance <= config["clear_gap"]:
            return f"{text} The deck has more {words} than it can use."
    return text


def title(gap: Gap, config: dict) -> str:
    feeds, pays = gap_words(gap, config)
    return f"Add more {pays if gap.missing == PAYOFF else feeds}"


def reason(gap: Gap, config: dict) -> str:
    """The numbers behind the title, which it is read after."""
    payoffs, enablers = len(gap.payoff_ids), len(gap.enabler_ids)
    feeds, pays = gap_words(gap, config)
    if gap.missing == PAYOFF:
        return f"The deck has {f'only {payoffs}' if payoffs else 'none'}, for {enablers} {feeds}."
    wanted = payoffs * config["short_of_enablers"]["enablers_per_payoff"]
    return f"The deck has {enablers or 'none'}. Its {payoffs} {pays} could use about {wanted}."


# ---- database ---------------------------------------------------------------------------------------------------

_CANDIDATES_SQL = """
SELECT oracle_id, edhrec_rank, (raw->'prices'->>'usd')::float
FROM card.cards
WHERE legal_commander AND color_identity <@ %s::text[] AND NOT oracle_id = ANY(%s)
"""

_COMBO_SQL = """
SELECT DISTINCT other.oracle_id
FROM card.combos c
JOIN card.combo_cards mine ON mine.combo_id = c.id AND mine.oracle_id = ANY(%s)
JOIN card.combo_cards other ON other.combo_id = c.id AND other.oracle_id <> mine.oracle_id
WHERE c.card_count = 2
"""


def load_candidates(conn, deck: list[DeckCard], rules: Rules) -> tuple[list[DeckCard], dict[str, Listing]]:
    """Every legal card in the commander's colours that is not in the deck, tagged like a deck card."""
    colours = sorted({colour for c in deck if c.board == "commander" for colour in c.color_identity})
    rows = conn.execute(_CANDIDATES_SQL, (colours, [c.oracle_id for c in deck])).fetchall()
    cards = load_deck_cards(conn, [(row[0], 1, "main") for row in rows], rules)
    return list(cards), {row[0]: Listing(row[1], row[2]) for row in rows}


def bracket_guard(conn, deck: list[DeckCard], combos: list[DeckCombo], target: int | None, settings: AnalysisSettings):
    """A check that adding a card keeps the deck within its target bracket (its estimated one without a target).
    A deck already over its target gets no card that is itself a bracket problem."""
    intent = Intent()
    now = bracket.estimate(deck, combos, intent, settings).estimate
    limit = target or now
    completes = {row[0] for row in conn.execute(_COMBO_SQL, ([c.oracle_id for c in deck],)).fetchall()}

    known: dict[str, bool] = {}

    def allowed(card: DeckCard) -> bool:
        if card.oracle_id not in known:
            known[card.oracle_id] = check(card)
        return known[card.oracle_id]

    def check(card: DeckCard) -> bool:
        pair = card.oracle_id in completes
        if not (card.game_changer or card.signals or pair):
            return True
        if now > limit:
            return False
        extra = [DeckCombo(id="new", card_count=2, oracle_ids=(card.oracle_id,))] if pair else []
        return bracket.estimate([*deck, card], [*combos, *extra], intent, settings).estimate <= limit

    return allowed


@dataclass
class PreparedDeck:
    """A deck, tagged and with its themes worked out."""

    deck: list[DeckCard]
    rules: Rules
    themes: list[dict]
    theme_config: dict


@dataclass
class Prepared(PreparedDeck):
    """The deck with its candidates, tagged the same way."""

    candidates: list[DeckCard]
    listings: dict[str, Listing]
    deck_ranks: dict[str, int | None]    # EDHREC rank per deck card


def deck_inputs(analysis: DeckAnalysis) -> list[tuple[str, int, str]]:
    return [(c.oracle_id, c.qty, c.board.value) for c in analysis.cards]


def prepare_deck(conn, inputs: list[tuple[str, int, str]], rules: Rules, rows: list | None = None) -> PreparedDeck:
    """inputs: (oracle_id, qty, board) of the deck. The same steps as service.compute(), up to the themes.
    `rows` are the stored AI-made keywords, when the caller has loaded them."""
    theme_rules = rules_module.load_theme_rules()
    cards = load_deck_cards(conn, inputs, rules)
    deck_rules, typal_themes = typal.apply(cards, rules, theme_rules["typal"])
    deck_rules, ai_themes = ai_keywords.apply(cards, deck_rules, ai_keywords.load(conn) if rows is None else rows)
    config = {**theme_rules, "themes": theme_rules["themes"] + typal_themes + ai_themes}
    return PreparedDeck(deck_cards(cards), deck_rules, deck_themes.deck_themes(cards, config), config)


def prepare(conn, inputs: list[tuple[str, int, str]], rules: Rules) -> Prepared:
    """The deck, and every card it could add. Slow: that is most of the card database."""
    rows = ai_keywords.load(conn)
    ready = prepare_deck(conn, inputs, rules, rows)
    candidates, listings = load_candidates(conn, ready.deck, rules)
    added = {k.id for k in ready.rules.keywords} - {k.id for k in rules.keywords}
    typal.tag_candidates(candidates, sorted(k for k in added if k.startswith(typal.KEYWORD_PREFIX)))
    ai_keywords.tag_candidates(candidates, rows, added)
    ranks = dict(conn.execute("SELECT oracle_id, edhrec_rank FROM card.cards WHERE oracle_id = ANY(%s)",
                              ([oracle_id for oracle_id, _, _ in inputs],)).fetchall())
    return Prepared(ready.deck, ready.rules, ready.themes, ready.theme_config, candidates, listings, ranks)


@dataclass(frozen=True)
class Cuts:
    cards: list[DeckCard]        # weakest first
    too_high: set[str]           # the cards that push the deck above its target bracket


def cards_to_cut(ready: Prepared, analysis: DeckAnalysis, combos: list[DeckCombo], gaps: list[Gap],
                 target_bracket: int | None, settings: AnalysisSettings, config: dict) -> Cuts:
    worst = max((x.edhrec_rank or 0 for x in ready.listings.values()), default=0)
    too_high = set(bracket.estimate(ready.deck, combos, Intent(target_bracket=target_bracket), settings).cards_to_cut)
    illegal = {c.oracle_id for c in ready.deck if not c.legal_commander}
    return Cuts(cuts.rank_cuts(
        ready.deck, combos,
        keep_values(ready.deck, analysis.edges, ready.deck_ranks, worst, ready.themes, ready.theme_config, config),
        too_high | illegal, gap_factors(gaps, config), config), too_high)


def engine_suggestions(conn, analysis: DeckAnalysis, combos: list[DeckCombo], rules: Rules,
                       target_bracket: int | None = None,
                       extra_turn_threshold: int | None = None) -> EngineSuggestions:
    """The engine suggestions for an analysed deck version."""
    config = rules_module.load_suggestion_rules()
    ready = prepare(conn, deck_inputs(analysis), rules)
    settings = AnalysisSettings(extra_turn_threshold=extra_turn_threshold or DEFAULT_EXTRA_TURN_THRESHOLD)
    allowed = bracket_guard(conn, ready.deck, combos, target_bracket, settings)
    gaps = find_gaps(ready.deck, ready.rules, ready.theme_config, ready.themes, config)
    scored = score_candidates(ready.candidates, ready.listings, ready.themes, ready.theme_config, config)

    counts = job_counts(ready.deck, config)
    cut = cards_to_cut(ready, analysis, combos, gaps, target_bracket, settings, config)

    def cut_model(card: DeckCard) -> CutCard:
        support = theme_support(card, ready.themes, ready.theme_config)
        supported = [t["name"] for t in main_themes(ready.themes, config) if t["name"] in support]
        above = target_bracket if card.oracle_id in cut.too_high else None
        return CutCard(oracle_id=card.oracle_id, name=card.name, themes=supported,
                       reason=cut_reason(card, supported, gaps, above, counts, config))

    def model(item: Suggestion) -> SuggestedCard:
        card, listing = item.card, ready.listings[item.card.oracle_id]
        return SuggestedCard(
            oracle_id=card.oracle_id, name=card.name, type_line=card.type_line, mana_cost=card.mana_cost or None,
            cmc=card.cmc, color_identity=card.color_identity,
            image_uris=ImageUris.model_validate(card.image_uris) if card.image_uris else None,
            game_changer=card.game_changer, edhrec_rank=listing.edhrec_rank, price_usd=listing.price_usd,
            score=round(item.score, 1), keywords=item.keywords, themes=item.themes,
            gaps=[g.keyword for g in gaps if fills(card, g, config)], categories=categories_of(card, config),
        )

    return EngineSuggestions(
        deck_version_id=analysis.deck_version_id,
        main_themes=[DeckTheme(**t) for t in main_themes(ready.themes, config)],
        gaps=[EngineGap(
            keyword=gap.keyword, name=gap.name, title=title(gap, config), theme=gap.theme, missing=gap.missing,
            payoffs=len(gap.payoff_ids), enablers=len(gap.enabler_ids), reason=reason(gap, config),
            payoff_ids=list(gap.payoff_ids), enabler_ids=list(gap.enabler_ids), cards=[model(i) for i in items],
        ) for gap, items in rank_gaps(gaps, scored, config, allowed)],
        categories=[SuggestionCategory(id=c["id"], name=c["name"], cards=[model(i) for i in items])
                    for c, items in rank_categories(scored, config, allowed)],
        cuts=[cut_model(c) for c in cut.cards],
    )
