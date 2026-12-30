> Exported from Claude artifact: https://claude.ai/artifact/RfwWxZtifzceSia2xJ72Gi
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# MVP3 breakdown: features and tasks

Planning only, written 2026-12-19 and updated with Donovan’s answers the same day. Based on `docs/tech-design.md`, `docs/archive/code-review.md`, `docs/developer-guide.md`, `research/deck-link-import.md` and the MVP3/MVP4 plan doc. Sizes: S is about a day, M a few days, L a week or more. They are estimates.

## Order at a glance

| Phase | Features | Why here |
| --- | --- | --- |
| A. Foundations | F0 | Everything else changes stored results or adds AI jobs. |
| B. Explain the scores | F1 breakdown, F2 engine clarity, F3 card notes | Uses pair strength that is already live. |
| C. Check and tune | F8 creature type synergy, F5 power tuning | Backend only. Needs F0.1 to be visible. |
| D. More ways in | F6 import: fixes and text input first, other sites after the flow works end to end | Independent of B and C, so it can run in parallel. |
| E. AI-made keywords | F7 | Last: needs retries and the version check. |

Phases B-C and D touch different services, so they can be built in parallel.

## F0. Foundations (from the code review)

| # | Task | Service(s) | Size | Notes |
| --- | --- | --- | --- | --- |
| 0.1 | One analysis version: hash of keywords, power weights, card prompt version, settings and a code constant. Check it on every read, including Focus. Record which cards had AI results so a late AI answer is picked up. | deck-analysis, hub, ai-gateway | S | Review finding 1. Do first. |
| 0.2 | Block cross-site calls: require `application/json` on writes, reject unknown `Host`, stop proxying `/api/v1/internal/*`, set Postgres passwords. | hub, web-app | S | Finding 3. |
| 0.3 | AI job retry with a delay, an attempt cap and duplicate skipping; retry the `ai-ready` callback. | ai-gateway | S | Finding 4. F2 and F7 add more jobs. |
| 0.4 | Fail at startup when a required keyword id (`ramp`, `tutor`, `draw`, `removal`, `wipe`, `recursion`) is missing. | deck-analysis | S | Finding 6. Needed before pruning or adding keywords. |
| 0.5 | Nightly `pg_dump` of `app` and `llm`, plus one `scripts/test-all` command; fix the flaky shared-state test. | scripts, compose | S | Finding 7 and test gaps. |

## F1. Per-pair score breakdown (M)

Show why two cards score what they do (relation, weight, role fit, engine factor, cost factor, combo).

- Analysis returns a `breakdown` on each edge (the numbers `strength.annotate()` already computes). Contract change, regenerate, update the mock server. Needs 0.1 because stored results lack it.
- Hub: include it in Focus and Card insight responses.
- Web: a breakdown panel when you select a link or a partner. The v5 mockups exist.
- Tests: unit test per factor; Playwright spec.
- Services: deck-analysis, hub, web-app.

## F2. Clearer engine-piece identification (M)

Today `is_engine()` is a text guess and invisible. Make it explainable first, then better.

- `is_engine()` returns the reason (which rule matched and the text fragment). Moves into rules data so it can be edited.
- Add Oracle Tag signals (e.g. repeatable-style tags) before text rules.
- Expose the engine flag and reason in Card insight and in the F1 breakdown (“treated as one-shot because...”).
- Optional: let the AI card pass flag engine/one-shot, shown as a source.
- Small tests set of known engine and one-shot cards.
- Services: deck-analysis, ai-gateway (optional), web-app. Do with F1.

## F3. Per-card AI notes (M)

Two parts, as decided.

- **Card note (generic).** One short note per card: what it does in Commander and its usual role. Cached globally by oracle id, card text hash and prompt version, so each card is written once and reused in every deck. Only decklist cards are written.
- **Deck note (specific).** The model receives the card’s generic note, the decklist, the deck summary and the card’s top partners, and writes a short note on what the card does in this deck. Stored per deck version and rewritten when the decklist or analysis version changes.
- Storage in `llm` (two tables), a hub endpoint, shown on the Deck page and Card insight. View-only, as agreed for AI output.
- Needs 0.3. Strict schema, cheap model, batches of about 25 cards.
- Services: ai-gateway, hub, web-app.

## F4. Check the 93 keyword relations (dropped 2026-12-20)

- Script (runs on your PC, since the cloud can’t reach the data sources): tag the cards in every Commander Spellbook combo, count which keyword pairs co-occur, and compare with the 93 relations.
- Report: relations with no support, strongly supported pairs that are missing, suggested weights. Output as a markdown report plus a proposed `keywords.yaml` diff you review.
- Also gives the tightness values for the pair strength tests you wanted.
- Services: card-data-ingest / deck-analysis (script), config rules. No AI in this check: it uses fixed data only, and AI pair discovery happens per deck in F7. Apply changes after 0.1 and 0.4.

## F8. Creature type (subtype) synergy (M)

Added by Donovan on 2026-12-19, built in Phase C on 2026-12-20. Today Wizard’s Staff has the Oracle Tag `typal-wizard`, but no keyword reads it, so it is never linked to the deck’s Wizards.

- Make a keyword for each creature type a deck cares about, from the `typal-` Oracle Tags (254 tags on 2,887 cards). Nobody lists the types by hand.
- Payoff side: cards with that tag. Member side: creatures of that type, changelings, and cards that make tokens of that type.
- Link them in pair strength, and show a type as a theme when enough cards share it. The number that counts as enough is to be set against your saved decks.
- Tests: Wizard’s Staff links to a Wizard and not to a creature of another type.
- Services: deck-analysis, web-app (keyword names and chips), config rules.

## F5. Power weight tuning, backend only (M)

- Dry run in the analysis service: analyse every saved deck with given weights, store nothing, return sub-scores and total before and after, including the unclamped score.
- A command (`scripts/tune-power`) that prints a table and writes a CSV.
- Weights are part of the analysis version (0.1), so saving them refreshes decks.
- Services: deck-analysis, scripts. No UI.

## F6. Import: text input first, other sites later

| # | Task | Service(s) | Size | When |
| --- | --- | --- | --- | --- |
| 6.1 | Import integrity: unique `(source_site, source_deck_id)`, lock on answering, keep your choices per deck, route an incomplete reimport to the choices screen, fix commander switching, response size limit. | hub, importer | M | MVP3 |
| 6.2 | Text input: parser for the two sample formats (sectioned text and `qty,Name` CSV), endpoint, Import page tab for pasting text or choosing a file. | importer or hub, web-app | M | MVP3 |
| 6.3 | Adapter interface plus saved sample responses per site, so a format change fails a test. | importer | S | Later |
| 6.4 | Moxfield adapter (needs a User-Agent approval from Moxfield). | importer | M | Skipped for now |
| 6.5 | TappedOut and Deckstats adapters. | importer | S each | Later, only if wanted |
| 6.6 | MTGGoldfish. | importer | S | Later, only if wanted |

Online import stays Archidekt only, the one site in use, until the whole flow works end to end. Rows 6.3 to 6.6 are not part of the MVP3 build.

## F7. AI-made keywords, tags and themes (L)

Decided direction: the AI proposes new keywords, they are accepted automatically with no approval step, and the app labels them as AI-generated wherever they appear.

1. Proposal job, run per deck: ask what interactions the current keywords miss, including card pairs that should link but don’t. Output: name, definition, example cards with roles, suggested relations. Structured, schema-checked.
2. Checks in code before accepting: patterns compile, the keyword matches at least 2 cards, the name is not a duplicate. A proposal close to an existing keyword is merged into that keyword and not added. Store every proposal and its outcome in `llm.tag_proposals`.
3. Auto-accept into an AI keyword overlay held in the database, separate from the curated `keywords.yaml`. Each AI keyword records the model, date and source deck, and can be switched off in the backend if it turns out badly.
4. The overlay is part of the analysis version (0.1), and the card pass checks cards for the new keyword.
5. Themes follow automatically, since engine keywords with 3+ holders become themes.
6. Labelling: the contract gets an `ai_generated` flag on keywords. The app shows an AI-generated label on those keywords in the keyword chips, keyword map, themes, Card insight and the keyword info popup.

- Needs 0.1, 0.3, 0.4 (F4, the combo baseline, was dropped).
- Services: ai-gateway, deck-analysis, hub, web-app, config.

Example proposals, to show the format. They are invented for illustration and not checked against the current 70 keywords.

| Proposed keyword | Definition | Example cards (role) | Suggested relations |
| --- | --- | --- | --- |
| Energy | Cards that create energy counters, and cards that spend them. | Aether Hub (enabler), Aetherworks Marvel (payoff) | energy to energy, weight 3 |
| Impulse play | Exile cards from your library and let you play them this turn. | Light Up the Stage (enabler), cards that reward casting from exile (payoff) | impulse play to cast triggers, weight 2 |
| Death payoffs | Cards that trigger when a creature dies. | Blood Artist (payoff) | Flagged as close to the existing death-trigger keyword. Likely merge, not add. |

Each proposal also carries a short reason and how many cards in the deck would hold it.

## Candidates from the code review not yet placed

- Deck list makes one analysis call per deck (finding 8, S).
- Send the request id downstream and log properly in Python (finding 9, S).
- Refresh stale docs (`backend-plan.md`, README).

* **Improvement noted (Donovan, 2026-12-19), not scheduled:** make the power bands per bracket and the health targets (lands, ramp, card draw, removal) settings you can edit in the app. Today the bands are in `power-weights.yaml` and the health targets are fixed in `deck.py`, and they disagree on lands (34 to 38 against 33 to 40). It needs F0.1 first so saved decks refresh. It also reverses the earlier backend-only rule for these values.

## Decided by Donovan

1. Foundations (F0) are done first, before any feature work.
2. Text input is in MVP3. Online import stays Archidekt only until the whole flow works end to end. Other sources come after.
3. Moxfield is skipped for now. Archidekt is the only site in use, so TappedOut, Deckstats and MTGGoldfish are not planned.
4. Card notes have two parts: a generic note per card, cached globally, and a deck-specific note built from it plus the decklist and summary. The deck-specific note is written on import, using a cheap, fast model.
5. The engine reason is shown on Card insight only.
6. The one-time relation check uses fixed data only (Spellbook combos). AI pair discovery runs dynamically per deck, with the AI-made keywords (F7).
7. Themes are engine keywords. AI-made themes are therefore new keywords flagged as engine.
8. A document describing the analysis engine and its flow is part of this MVP: [How the analysis engine works](https://claude.ai/artifact/95z4ghPeiJvWg98W9Rbjpm). Update it as the engine changes.
9. AI-made keywords are accepted automatically, with no review step, and are labelled as AI-generated in the app.

## Still open

1. **AI-made keywords:** Decided: they are applied automatically and labelled as AI-generated in the app (see the decided list above).
