# Agent E · analysis: deck engine (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** the per-deck maths except bracket and power: stats, card groups, synergy edges and scores, the keyword
map, the focus graph, themes and health checks. Everything is **pure functions** (no database, no HTTP).

**You own:** `py/analysis/deck.py`, `py/analysis/synergy.py`, `py/analysis/themes.py`,
`py/analysis/tests/fixture_deck.py`, `py/analysis/tests/test_deck.py`, `py/analysis/tests/test_synergy.py`, `py/analysis/tests/test_themes.py`.

**No database for you.** Tests run in the container without a test DB.

**Read first**
- `py/analysis/types.py` (`DeckCard`, `CardTag`: your input) and `py/analysis/rules.py` (`load()`: keyword ids, relations)
- `py/common/mtg_common/analysis_models.py`: your **outputs** are these Pydantic models: `DeckStats`, `CurvePoint`, `Pips`,
  `SynergyEdge`, `KeywordMap`, `KeywordStat`, `KeywordPair`, `FocusGraph`, `FocusNode`, `FocusGroup`, `Themes`, `Theme`,
  `ThemeGap`, `HealthCheck` (and their enums). Read the field descriptions in `contracts/common.yaml` too.
- `rules/keywords.yaml` header comment (how relations link cards)
- `docs/reference/mockups/V3Synergy.dc.html`: its `DATA` array (card name, category, mockup keyword names) is your test fixture,
  and its `REL` array matches the `relations` in the rules file.

**Allowed packages:** standard library, `pydantic`, `networkx` (only if it really helps), `pytest`.

## Definitions (follow exactly)

- **Deck cards** = cards with `board` commander or main (`card.in_deck`). Maybe-board cards are ignored everywhere here.
- **Synergy cards** = deck cards that are not lands (`not card.is_land`).
- **Edge:** for every unordered pair of different synergy cards X, Y and every relation `(a, b)` in `rules.relations`:
  if `a in X.keywords()` and `b in Y.keywords()`, add `SynergyEdge(a=X.oracle_id, b=Y.oracle_id, keyword_a=a, keyword_b=b)`;
  and if `a in Y.keywords()` and `b in X.keywords()`, add the edge the other way round. A pair can have several edges.
  When `a == b` is not in the relations, two cards that share a keyword are not linked by it. Output order: sorted by `(a, b, keyword_a, keyword_b)`.
- **Links** of a card = the number of **distinct other cards** it shares at least one edge with.
  **Score** = `round(links / max_links * 100)` over synergy cards (0 for everyone when `max_links` is 0). Lands get links 0, score 0.

## `py/analysis/deck.py`

- `card_group(card) -> str`: `"Commander"` if board is commander; `"Land"` if `card.is_land`; else the first of
  Creature, Planeswalker, Battle, Artifact, Enchantment, Instant, Sorcery found in the front face of `type_line`
  (the part before `" // "`); else `"Other"`.
- `stats(cards) -> DeckStats`: over deck cards, weighted by `qty`: `total_cards`; `lands`; `nonlands`;
  `avg_mana_value` = mean `cmc` of non-land cards, 2 decimals (0 if none); `curve` = 8 `CurvePoint`s for mv 0..7
  (7 = 7 or more, from `int(cmc)`), non-land only; `pips` = count of each symbol in `mana_cost`: `{W}`→W, `{2/W}` and
  `{W/P}`→W, hybrid `{W/U}` counts W and U, `{C}`→C, numbers and `{X}` ignored, both faces of `"A // B"` counted;
  `color_identity` = union of the commanders' identities in WUBRG order (empty list when there is no commander).
- `health(cards, stats) -> list[HealthCheck]`, in this order and with these ids:
  - `card_count`: pass when `total_cards == 100`, else fail: `"The deck has 99 cards; Commander decks have exactly 100."`
  - `land_count`: pass when 33–40 lands, else warn (`"34 lands"` style messages, say whether it's low or high).
  - `color_identity`: fail listing every deck card whose `color_identity` isn't a subset of the commanders' identity;
    warn when there is no commander (`"No commander, so colour identity can't be checked."`).
  - `ramp`, `draw`, `removal`: deck cards (non-land) with keyword `ramp` / `draw` / `removal`; pass at ≥8 / ≥8 / ≥5, else warn.
    `oracle_ids` lists the counted cards.
  - `legality`: fail listing deck cards with `legal_commander == False`, else pass.
  Labels: Cards, Lands, Colour identity, Ramp, Card draw, Removal, Commander legality. Messages are one short plain sentence.

## `py/analysis/synergy.py`

- `edges(cards, rules) -> list[SynergyEdge]`
- `link_counts(cards, edges) -> dict[str, int]` (every deck card's oracle_id is a key) and `scores(link_counts, cards) -> dict[str, int]`
- `keyword_map(cards, edges, rules) -> KeywordMap`: `keywords` = one `KeywordStat` per rules keyword (rules order) that at
  least one synergy card has: `count`, `enabler_count` / `payoff_count` (cards having that keyword with that role),
  `oracle_ids` (sorted by card name), `in_rule` (keyword appears in any relation). `pairs` = one `KeywordPair` per relation
  (rules order) where both sides have cards: `a_ids`, `b_ids` (sorted by name), `weight` = number of distinct unordered
  card pairs `{X, Y}`, X ≠ Y, with X in `a_ids` and Y in `b_ids`.
- `focus(cards, edges, center_id, depth=1) -> FocusGraph`: raise `KeyError` if `center_id` isn't a synergy card.
  Nodes: the centre (depth 0), cards with an edge to it (depth 1), and for depth 2 the cards linked to depth-1 cards
  (depth 2). Each node's `score` is its synergy score. Edges: every edge touching the centre; at depth 2 also edges between
  a depth-1 and a depth-2 node. `groups`: for each keyword the centre has, the cards linked to the centre by an edge in which
  the centre holds that keyword (skip empty groups). `rank` = 1 + number of synergy cards with more links than the centre.

## `py/analysis/themes.py`

- `themes(cards, edges, rules) -> Themes`: one `Theme` per **engine** keyword (rules `engine: true`) with at least 3 synergy
  cards, sorted by `card_count` desc then rules order. `core_ids` = cards whose only engine keyword is this one;
  `bridge_ids` = cards with this keyword and at least one other engine keyword (both sorted by name).
  `strength` = `round(100 * card_count / largest card_count among themes)`.
  `gaps`: for each relation partner `P` of this keyword (other side of any relation; skip `P == keyword`), if fewer than 3
  synergy cards have `P`, add `ThemeGap(keyword=P, have=<count>, need=3)`.
  `outside_count` = synergy cards with no engine keyword.

## Test fixture: `py/analysis/tests/fixture_deck.py`

Build `korvold_deck(rules) -> list[DeckCard]` from the V3 mockup's `DATA` array (copy the 66 rows into the file as Python data).
Map the mockup keyword names to ids with the rules file (`rules.keywords[i].name` → `.id`, e.g. `"Sac outlet"` → `sac_outlet`;
`"Dies trigger"` → `dies_trigger`). Role: `payoff` for sac_trigger and dies_trigger, `enabler` for everything else.
Category `"Commander"` → board commander, otherwise main. Use made-up oracle_ids `"oid-<n>"`, `type_line` from the category
(e.g. `"Creature"` for Payoffs/Sac outlets/Fodder/Recursion, `"Sorcery"` for Ramp/Tutors/Removal/Board wipes, `"Instant"` for
Card draw; Korvold `"Legendary Creature — Dragon Noble"`), `cmc` 3, `color_identity` `["B","R","G"]` for Korvold and `["B"]`
otherwise. Add 34 basic lands (`"Basic Land — Swamp"`, qty 34 in one row) so the deck totals 100.

## Acceptance (you run these)

```
docker compose run --rm --no-deps analysis pytest -q analysis/tests/test_deck.py analysis/tests/test_synergy.py analysis/tests/test_themes.py
```

Tests must include:
- stats on the fixture: `total_cards == 100`, `lands == 34`, curve has 8 points; pips for `"{2}{B}{B/G}{W/P}"` give B 2, G 1, W 1.
- `card_group`: an "Artifact Creature" is Creature; a "Land Creature" with `is_land` is Land; the commander is Commander.
- health: the fixture passes card_count; removing one card fails it with a message mentioning 99; a blue card in a B/R/G
  deck fails colour identity and lists that card.
- edges: two cards with only `sac_outlet` aren't linked; a `sac_outlet` card and a `dies_trigger` card are linked by one edge.
- on the fixture: Korvold has the highest link count; Sol Ring (ramp only) has 0 links and score 0; every relation in the rules
  appears in `keyword_map.pairs`; ramp/draw/removal/tutor keywords have `in_rule == False`.
- focus on Korvold depth 1: centre depth 0, every node linked to it, `rank == 1`, a `sac_outlet` group exists; focus on a
  maybe-board or land id raises `KeyError`.
- themes on the fixture: `sac_outlet` and `dies_trigger` themes exist; Korvold is a bridge card in the `sac_outlet` theme;
  strengths are 1–100 with the largest at 100.
- every function's output validates (it is a Pydantic model instance; call `.model_dump(mode="json")` without error).
