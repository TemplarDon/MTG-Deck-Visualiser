# Agent S · web: Card insight page (read-only)

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both. The MVP1 rule "no AI features" in
WEB-COMMON no longer applies to you: this page shows the AI's results. It is **read-only**: there is no button to confirm, correct,
rate or edit anything the AI said.

**Goal:** a page that explains one card in one deck: what it is, its keyword tags and where each tag came from (rules, Scryfall tag,
card type, or AI with its reason), what the AI removed, its synergy partners, combos and bracket notes.

**You own:** `web/src/app/decks/[id]/cards/[oracleId]/page.tsx`, `web/src/components/insight/**`, `web/tests/insight.spec.ts`.

**Read first:** `docs/reference/mockups/` (no Card insight mockup is in v4; follow the look of `V4Deck.dc.html`'s side panel and use the
same tokens), `contracts/api.yaml` (`CardInsight`, `CardPartner`), `contracts/common.yaml` (`Tag` with `source` regex | oracle_tag | type | ai
and `reason`; `CardAITags`; `AnalysedCard`), `web/src/api/client.ts` (`api.getCardInsight`, `api.getDeck` for keyword names and colours),
`web/src/components/ui/*`, `web/mock/server.mjs` (its header lists the AI mock behaviour).

## Page `/decks/[id]/cards/[oracleId]`
Load `api.getCardInsight(id, oracleId)` and `api.getDeck(id)` (for `analysis.keywords` names, colours and badges) in parallel.

1. Back link "← Deck" to `/decks/{id}`, then a two-column layout (one column under 900 px):
   - Left: the card image (`image_uris.large` or `normal`), mana cost, type line, Oracle text (keep its line breaks).
   - Right: name (h1), group and board ("Main deck", "Commander", "Maybeboard"), `Synergy <score>`, `Links <n>`, badges.
2. **"What it does"**: the AI's one-sentence `ai.note`, labelled "AI note" with the model name in small muted text
   (e.g. "AI note · gpt-6-luna"). When there is no `ai`, show "No AI note yet." (or nothing if the deck's AI state is off).
3. **"Keyword tags"**: one row per tag: `KeywordBadge`, role ("Enabler" / "Payoff"), and a source label:
   regex → "Rules text", oracle_tag → "Scryfall tag", type → "Card type", ai → "AI" plus the `reason` in quotes underneath.
   Then **"Removed by the AI"** (only when `removed_by_ai` is not empty): each keyword with its reason, struck through.
   A one-line legend under the list: "Rules text, Scryfall tag and Card type come from fixed rules. AI tags come from the card pass."
4. **"Works with"**: `partners` as a list of buttons/links (name, score, and the linking keywords as `KeywordBadge`s without names),
   each linking to that card's insight page; show the first 12 with "Show all <n>".
5. **"Combos"**: each combo's card names (link to their insight pages when in the deck) and `produces`.
6. **"Bracket"**: `bracket_notes` as plain sentences; nothing when empty.
7. A "Focus graph →" link to `/decks/{id}/synergy?view=focus&card={oracleId}`.

States: loading skeleton; 404 → "This card isn't in this deck." with a link back; other errors → `ErrorState` with retry.

Also make the page reachable: **you may not edit the Deck or Synergy pages** (another agent owns the Deck page). Agent T adds the links.

## Acceptance
Commands in `WEB-COMMON.md` with `tests/insight.spec.ts`, against the mock. The spec must cover:
- Korvold's page (read its oracle_id from `web/mock/data/deck-1.json`) shows the name, an AI note, at least one tag with source "AI"
  and its reason, and a "Works with" list whose first entry has the highest score.
- clicking a partner opens that card's insight page.
- an unknown oracle id shows "This card isn't in this deck."
- there are no buttons or inputs that change data (assert the page has no `input`, `textarea` or `select`).
- no horizontal page scroll at 375 px.
