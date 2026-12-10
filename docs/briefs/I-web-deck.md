# Agent I · web: Deck overview

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both.

**Goal:** build the Deck overview page from the v4 Deck mockup, wired to `GET /decks/{id}` and `PUT /decks/{id}/intent`.

**You own:** `web/src/app/decks/[id]/page.tsx`, `web/src/components/deck/**`, `web/tests/deck.spec.ts`.

**Read first**
- `docs/reference/mockups/V4Deck.dc.html`: copy its layout, spacing and wording. The visible markup is inside `<x-dc>`;
  `{{...}}` are placeholders filled by `renderVals()` in the script at the bottom, which shows every computed value and state.
- `contracts/api.yaml` `DeckDetail` and `contracts/common.yaml` `DeckAnalysis` (with `AnalysedCard`, `DeckStats`, `HealthCheck`,
  `Bracket`, `BracketRule`, `Power`, `KeywordDef`); read every field description.
- `web/src/api/client.ts`, `web/src/components/ui/*`, `web/mock/data/deck-1.json` (real data; use it to check your page)

## Page `/decks/[id]`

Everything comes from one `api.getDeck(id)` call. If `stale` is true, show a thin banner: `"Card data has changed since this
deck was analysed."` with a "Re-analyse" button that calls `api.putIntent(id, deck.intent)` and replaces the deck with the result.

1. **Header:** `"Commander · <colour names> · Imported from Archidekt link"` (link to `source_url`, opens in a new tab), the deck name (h1).
2. **Summary tiles** (one row, wrapping on small screens), as in the mockup:
   - Cards: `<total_cards> / 100`, `"<lands> lands · <nonlands> spells"`.
   - Mana curve: small bar chart of `stats.curve` (0–7+), label `avg <avg_mana_value>`. Bars are divs with heights, each with a title like `"3 mana: 12 cards"`.
   - Colour pips: `ManaPips` with counts from `stats.pips` (skip zero colours).
   - Deck synergy: average `score` of non-land deck cards `"/ 100 avg"`, and `"<n> of <nonlands> spells feed the engine"` (cards with `links > 0`). Links to `/decks/{id}/synergy`.
   - Bracket: `"Bracket estimated"`, `B<estimate> <estimate_name>`, and the aim line: target set and over → `"You aim for <t> · <over_by> over"`
     (warn border and text, not colour alone); matches → `"Matches your aim of <t>"`; no target → `"No target set"`. Clicking scrolls to Bracket check.
   - Power level: `"band <min>–<max>"`, `<score> / 10`, and `"Most from <names of the two highest sub-scores, lower-case>"`.
3. **Health checks** row: one compact item per `analysis.health` entry with a status word (Pass / Check / Fail) and its message; items
   with `oracle_ids` list those card names in a details/summary toggle.
4. **Card stacks:** controls "Show" (All, Commander + main, Maybeboard; counts in each) and "Group by" (Type, Keyword).
   Type groups follow `AnalysedCard.group` in the enum order; Keyword groups use each card's first tag's keyword (cards without tags in "No keyword").
   Each card row: small art (`image_uris.art_crop` or `small`), name, `×qty` when qty > 1, `Badge`s, type line, and `Synergy <score>`.
   Selecting a card (click or Enter) opens the side panel.
5. **Side panel** for the selected card: name, type, large image, badges, `"Synergy score <score>"`, `"Links by keyword"`: count of
   the card's edges per keyword from `analysis.edges` (where the card is `a`, use `keyword_a`; where it is `b`, `keyword_b`) using `KeywordBadge`,
   `"Keyword tags · rules"` listing its tags with `KeywordBadge` and role, `"Strongest partners"`: the up to 5 linked cards with the highest
   scores, and a "Focus graph →" link to `/decks/{id}/synergy?view=focus&card=<oracle_id>`. For a card with bracket badges, a line saying
   why (e.g. `"Game Changer: counts toward Bracket 3's limit of 3."`, `"Part of a two-card combo: puts the deck in Bracket 4."`).
   **No AI note, no "Edit tags", no "Card insight" link** in MVP1.
6. **Bracket check panel:** big `<estimate>` with `BRACKET` and the name; `"Estimated from the card list. The highest rule below sets it."`;
   "Your target" picker 1–5 and "?" bound to `deck.intent.target_bracket` — changing it calls `api.putIntent(id, {...intent, target_bracket})`
   and replaces the deck with the response (show a small saving state); then one row per `bracket.rules` entry: name, value, a status word
   (Clear / Raises to B<floor> / Not legal), detail, and its card names as chips (chips for cards in `cards_to_cut` get a "cut" marker);
   matched combos listed under the combo rule with their `produces`; then "What the list can't show" listing `bracket.unknowns`.
7. **Power panel:** `<score> / 10`, the six sub-scores as labelled bars (value and `×weight`), their driver card names on hover/title, and the
   text: `"Weighted average of six scores from card tags = <raw_score>, kept inside Bracket <estimate>'s band of <min>–<max>. Calculated by fixed rules, not by AI. There is no official power scale, so treat it as a rough guide."`
8. **Card badges legend** as in the mockup (GC Game Changer, COMBO Two-card combo, MLD Mass land denial, XT Extra turn).

Error states: 404 → `"This deck doesn't exist any more."` with a link to My decks; 503 → the API message with a Try again button.

## Acceptance

Run the commands in `WEB-COMMON.md` with `tests/deck.spec.ts` against the mock (`/decks/1`). The spec must cover:
- The tiles show the card total, the bracket `B<n>` and the power score from `web/mock/data/deck-1.json` (read the file in the test to get the expected values).
- Changing the target in Bracket check to 2 sends `PUT /api/v1/decks/1/intent` with `target_bracket: 2` and the Bracket tile then says it is over.
- Selecting a card with a `GC` badge (if the mock deck has none, any card) opens the side panel with its synergy score.
- Group by Keyword changes the stack headings.
- No horizontal page scroll at 375 px wide.
