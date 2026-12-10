# Agent J · web: Synergy workspace

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both.

**Goal:** build the Synergy workspace from the v3 Synergy mockup: one page with three views (Keyword map, Themes, Focus) that share
a selected keyword and card.

**You own:** `web/src/app/decks/[id]/synergy/**`, `web/src/components/synergy/**`, `web/tests/synergy.spec.ts`.

**Allowed library:** `d3-force` (already installed) for the Themes layout only. No other chart or graph library. Draw with inline SVG.

**Read first**
- `docs/reference/mockups/V3Synergy.dc.html`: copy its layout, interactions and wording. Its script (bottom of the file) shows exactly
  how the map, themes and focus views are computed and laid out; port that logic to React/TypeScript.
- `contracts/common.yaml`: `KeywordDef`, `KeywordMap`, `KeywordStat`, `KeywordPair`, `Themes`, `Theme`, `SynergyEdge`, `AnalysedCard`, `FocusGraph`
- `web/src/api/client.ts`, `web/src/components/ui/*`, `web/mock/data/deck-1.json`

## Data

One `api.getDeck(id)` on load (keyword map, themes, edges and cards are all in `analysis`). The Focus view also calls
`api.getFocus(id, oracleId)` when the focused card changes. Keyword names, colours and two-letter badges always come from
`analysis.keywords` (never hard-code keyword ids: the rules file will be replaced).

## Page `/decks/[id]/synergy`

- Header: `"<deck name> · <total_cards> cards"`, h1 "Synergy", and the stat line
  `"<n> of <nonlands> spells feed the engine · <edge pair count> card links from <relation count> keyword rules"`
  (cards with links > 0; distinct unordered card pairs in `edges`; `keyword_map.pairs.length`).
- Tabs: Keyword map · Themes · Focus (`role="tablist"`, arrow keys move between tabs). The active view and selection live in the URL
  query (`?view=map|themes|focus&kw=<keyword>&card=<oracle_id>`) so links from the Deck page work and Back works.
- **Context bar** ("Carried across views"): a Keyword chip (selected keyword name) and a Card chip (selected card name and score).
  Pressing the Keyword chip opens the Keyword map with it selected; pressing the Card chip opens Focus on that card.

### Keyword map view
- An SVG of keyword circles (one per `keyword_map.keywords` entry with `in_rule`), radius by `count`, coloured by keyword colour with the
  two-letter badge and name, laid out on a circle as in the mockup; lines for `keyword_map.pairs` with stroke width by `weight` and the
  weight number on a small label you can select.
- Keywords with `in_rule == false` are listed below: `"Not in a rule yet: <name> · <count>, ..."`.
- Selecting a keyword: side panel with its name and definition, "Connects to" (partner keywords with pair weights), and its cards
  (select one to make it the selected card). Selecting a pair label: the pair panel `"<A> × <B>"`, `"<weight> card pairs. Every card on
  the left works with every card on the right."`, the two card lists, and "Back to <A>".

### Themes view
- One hub per `themes.themes` entry (keyword colour, badge, name, card count) and dots for their cards: core cards cluster around their
  hub; bridge cards sit between their hubs (use `d3-force` with link forces to each of the card's theme hubs, run a fixed number of ticks
  synchronously, no animation) and get a ring in their second theme's colour.
- Caption from the mockup, with `"<outside_count> spells carry no engine theme."`
- Selecting a hub opens the theme panel: name, definition, Cards / Core / Bridges counts, strength, the bridge list (with the other
  themes' badges) and the core list, and gaps as `"Needs more <keyword>: <have> of <need>"`. Selecting a dot selects that card.

### Focus view
- Centre card with its group, name, `Synergy <score>`, `Links <n>`, `Rank <rank> / <synergy card count>`.
- "Linked through": one pill per `groups` entry (badge, keyword name, count); selecting a pill filters the ring to that group and
  sets the selected keyword.
- An SVG radial layout: centre in the middle, depth-1 nodes on a ring, grouped by keyword, with edges as lines; node labels are buttons.
  Selecting a node makes it the new centre.
- A "Find a card" search box listing synergy cards by name with their score.
- **Zero-link card:** `"No synergy links"` and `"None of this card's keywords appear in the rules. It may still earn its slot as a staple."`
  (no Card insight link in MVP1).

Accessibility: every circle, dot, node and pill is a real `<button>` or has `role="button"` with `tabIndex=0`, an `aria-label`
(e.g. `"Sac outlet, 12 cards"`), and Enter/Space handling. A visually hidden list mirrors each SVG for screen readers.

## Acceptance

Run the commands in `WEB-COMMON.md` with `tests/synergy.spec.ts` against the mock (`/decks/1/synergy`). The spec must cover:
- The map shows a circle for each in-rule keyword in `deck-1.json` (read the file in the test).
- Selecting a keyword on the map, then switching to Themes keeps it in the Keyword chip.
- Selecting a card in the keyword panel and pressing the Card chip opens Focus centred on it (`?view=focus&card=` in the URL).
- `/decks/1/synergy?view=focus&card=<a land or zero-link card's id>` shows the zero-link state.
- Tabs switch with the arrow keys.
- No horizontal page scroll at 375 px wide.
