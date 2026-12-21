> Exported from Claude artifact: https://claude.ai/artifact/AFaJN74zAVbccqj5zgQAvf
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# MTG Deck Visualiser: Technical Requirements

Oct 3, 2026 · @Donovan

## Summary

Everything the app needs already exists as free public data, so the build is mostly ingestion, a scoring engine and a UI. The chosen path is a personal web app (React front end, small API, Postgres) run locally with Docker Compose and fed by a weekly import of Scryfall bulk data, Scryfall Oracle Tags for card categories, and Commander Spellbook combos, with Claude analysing each card the first time it appears in an imported deck, and each deck on demand.

| Need | Recommended source or tool | Why |
| --- | --- | --- |
| Card database | [Scryfall bulk data](https://scryfall.com/docs/api/bulk-data) (Oracle Cards + Default Cards), refreshed weekly | Free, complete, updated every 12 hours, keyed by stable oracle\_id |
| Card images | Scryfall image URLs, cached on demand | Six sizes including a 745 x 1040 PNG; no need to mirror every image up front |
| Card categories (ramp, removal, draw) | [Scryfall Oracle Tags](https://scryfall.com/docs/tagger-tags) bulk file | Community-curated functional tags, already mapped to oracle\_id |
| Keywords | Scryfall keyword catalogs or [MTGJSON](https://mtgjson.com/downloads/all-files/) Keywords file | Official keyword list, kept current per set |
| Combos | [Commander Spellbook](https://spacecowmedia.github.io/commander-spellbook-backend/api.html) variants.json export + find-my-combos API | MIT-licensed, the de facto combo database |
| Synergy relationships | Our own curated rule file, seeded from tags | Nobody publishes this; it is the product's core IP |
| Card role and fit | Claude API: per-card analysis of decklist cards, live calls for per-deck review | Only cards in imported decks are analysed, and each result is stored and reused for every later deck |

## Card database

Use Scryfall bulk files as the source of truth and load them into our own database, rather than calling Scryfall per card. Their guidelines ask for local storage and a delay of 50 to 100 ms between live requests, and gameplay data only needs refreshing weekly or after a set release ([API guidelines](https://scryfall.com/docs/api)).

| File | Size (Jan 2025) | Use in the app |
| --- | --- | --- |
| Oracle Cards | 148 MB | One row per unique card: rules text, type line, keywords, colours, legality. The lookup table for parsing and synergy |
| Default Cards | 462 MB | One row per printing: set code, collector number, image URLs. Resolves "Sol Ring (C21) 263" to the exact art |
| Rulings | 21.9 MB | Optional context for the LLM prompt |
| All Cards | 2.15 GB | Not needed: every language and printing |

**Storage shape.** Postgres with a `cards` table keyed by `oracle_id` and a `printings` table keyed by Scryfall `id`, plus a name index that handles split, adventure and double-faced names ("Fire // Ice"). Keep the raw JSON in a JSONB column so new fields need no migration. SQLite is fine for a prototype; MTGJSON also ships ready-made SQLite and Postgres dumps if we want to skip writing the importer.

**Images.** Scryfall serves six sizes per printing: png 745 x 1040, large 672 x 936, normal 488 x 680, small 146 x 204, plus art\_crop and border\_crop ([image docs](https://scryfall.com/docs/api/images)). The stacked deck view needs `normal` for stacks and `large` or `png` for the hover preview. Rather than mirroring tens of thousands of PNGs, store the image URLs and cache each image the first time a user's deck needs it.

**Rules we must follow.**

- Scryfall: no cropping, covering or recolouring the copyright and artist line; credit the artist when showing art\_crop; no paywalling of Scryfall data; the app must add value beyond repackaging it.
- Wizards [Fan Content Policy](https://company.wizards.com/en/legal/fancontentpolicy): if the app is ever made public, it must be free to access (no required payment, subscription or email registration), ads and donations are allowed, and the footer must carry the unofficial Fan Content disclaimer.
- Prices in the bulk files go stale after 24 hours, so show them only as rough values.

**Rate limits.** Rate limiting is not a concern for this pipeline, because it calls the rate-limited API once per run and fetches everything else from Scryfall's file servers, which have no limit.

| Host | Limit | Our usage |
| --- | --- | --- |
| api.scryfall.com: /cards/search, /cards/named, /cards/random, /cards/collection | 2 requests per second | Not used by the pipeline |
| api.scryfall.com: all other endpoints, including /bulk-data | 10 requests per second | 1 call per run, to list the bulk files |
| data.scryfall.io (bulk files), cards.scryfall.io (images) | No rate limit | All downloads |

A 429 response blocks access for 30 seconds, and repeated overload can lead to a ban ([rate limits](https://scryfall.com/docs/api/rate-limits)). Every request must send a User-Agent naming the app and version (for example MtgExampleApp/1.1) and an Accept header ([Scryfall API blog](https://scryfall.com/blog/category/api)). Each bulk entry lists `type`, `updated_at`, `size` and `download_uri` ([bulk data docs](https://scryfall.com/docs/api/bulk-data)), and the Oracle Tags entry also offers a gzipped `jsonl_download_uri` ([example use](https://github.com/codwats/prism/issues/294)).

**Ingestion script.** scryfall\_ingest.py uses only the Python standard library. It lists the bulk files, re-downloads only those whose `updated_at` changed, streams them into SQLite without loading the whole file into memory, and then runs checks such as name lookups, the Sol Ring (C21) 263 printing, keywords and tags. Offline tests against a mock Scryfall passed: headers sent, one API call, 429 retry after 30 seconds, unchanged files skipped, and 40,000-card files parsed correctly. Live runs on Donovan's PC on 3 October 2026 passed all 18 checks. The first run took 40 seconds: it downloaded 115 MB and loaded 34,664 cards, 118,469 printings, 4,560 Oracle Tags with 235,026 card links, and 79,706 rulings, giving a 399 MB database. A repeat run took 1 second and downloaded nothing. There were no rate-limit errors. Live data surfaced three traps, now handled: art-series and "front card" helper cards reuse real card names, so they are excluded; names are matched on the full name first, then on face names; and tag weights are kept. Fifteen names still belong to more than one card, mostly Un-set variants and playtest cards such as the Mystery Booster Red Herring, so when a name is ambiguous the deck parser should prefer the set and number from the export, then the Commander-legal card, and otherwise ask the user.

## Deck import

One tolerant text parser plus a CSV header mapper covers every major site, because they all export variations of "quantity, name, optional set and number". Matching then goes name to `oracle_id` (for synergy) and set plus collector number to a printing (for the image).

| Source | Shape of a line or row | Notes |
| --- | --- | --- |
| Plain text (any site) | `4 Lightning Bolt` | Quantity may be written `4x`; set and number are optional |
| MTG Arena / Moxfield text | `1 Sol Ring (C21) 263` | Section headers such as `Commander`, `Deck`, `Sideboard`; Moxfield adds user tags as #Ramp and marks foils with `*F*` |
| Archidekt text | `1x Sol Ring (c21) 263 [Ramp]` | The bracket holds the user's own category: worth keeping as a hint |
| Moxfield CSV | Count, Name, Set Code, Collector Number, Condition, Language, Foil, Tags, Last Modified | Tags column carries user categories |
| Archidekt CSV | Deckbox-like columns plus Tags and Category | Category maps straight to our stacks |
| Deckbox CSV | Count, Name, Edition, Card Number, Condition, Language, Foil, ... | Edition is a set name, not a code |
| MTGGoldfish CSV | Quantity, Card, Expansion, Price, Condition, Language, Foil |  |

Column lists come from [Scrytics](https://scrytics.com/blog/mtg-collection-import-export) and [ManaBox](https://manabox.app/guides/decks/import-export/); the Archidekt bracket and Moxfield foil markers are from my own knowledge and should be checked against a real export.

**Parser requirements.**

- Strip foil, etched and tag markers before matching, but keep user tags as category hints.
- Detect sections by header lines or a blank-line split (Arena puts the commander first).
- Match names case-insensitively, accept either face of a double-faced card, and fuzzy-match typos with a "did you mean" step instead of failing the whole import.
- Report unmatched lines back to the user rather than dropping them.
- Import from a deck URL later: Moxfield and Archidekt have no official public API, so URL import is a nice-to-have that may break.

**Donovan's sample exports** are saved in the project's samples folder, and the parser plan covers both.

| Sample | Shape | What the parser must handle |
| --- | --- | --- |
| tasha-moxfield-text.txt | `1x Name (set) number`, with Commander, Mainboard and Maybeboard headers | Commander section sets the commander; Maybeboard is kept but excluded from the deck; set codes are lowercase; The List collector numbers look like `RNA-57`; double-faced names such as "Dirgur Focusmage // Braingeyser" |
| artifacts-quantity-name.csv | Headerless `quantity,name`, names with commas in double quotes | Detect a CSV with no header row; a real CSV reader is needed for quoted commas; no set or number, so images use each card's default printing; no commander marker, so the user picks one from the legendary creatures |

The CSV holds 110 cards rather than 100, so the importer should report the count and let the user mark the commander and any cuts. Both samples were checked: the text file parses to 1 commander, 99 main deck cards and 28 maybeboard cards, and the CSV reads as 106 rows with no malformed lines.

## Categories, keywords and synergy

Synergy should be scored from "enabler and payoff" pairs, not from keyword-to-keyword matching. Scryfall's `keywords` field only lists keyword abilities and actions (Flying, Proliferate), while most real synergy lives in plain rules text such as "whenever a creature dies" or "put a +1/+1 counter". So every card gets three layers of facts, and a curated rule file connects them.

1. **Card facts (free, from Scryfall):** keywords, card types, creature subtypes, colour identity, mana value.
2. **Functional categories (from Oracle Tags):** ramp, removal, draw, board wipe, tutor, sacrifice outlet, token generation and so on. These drive the stacks view. Scryfall now publishes an Oracle Tags bulk file mapped to `oracle_id` ([tags API](https://scryfall.com/docs/api/tags), used by [this Cockatrice change](https://github.com/Cockatrice/Cockatrice/pull/7337)), which corrects the earlier research note that tags were search-only. We expose a curated subset of about 15 to 25 deck-building categories and map the hundreds of raw tags onto them.
3. **Mechanics (ours):** a vocabulary of roughly 100 to 200 hooks, each card marked as an **enabler** (makes the thing happen) or a **payoff** (cares that it happens). Example: a token maker enables `creature-enters` and `has-fodder`; a sacrifice outlet enables `creature-dies`; Blood Artist is a payoff for `creature-dies`. Regex rules over oracle text plus Oracle Tags give the baseline tags. When a card first appears in an imported deck, Claude reads it and can correct or add tags, with human spot checks on top.

**The curated relationship file** is the product's core asset: a versioned YAML or JSON file in the repo, reviewed like code. Each entry names a mechanic, its enablers, its payoffs, a weight and a one-line reason the UI can show.

```yaml
- id: creature-dies
  enablers: [sacrifice-outlet, board-wipe, fight, token-generation]
  payoffs: [death-trigger, aristocrats-drain]
  weight: 3
  reason: "Creatures dying fuels death triggers"
- id: counters-plus-one
  enablers: [puts-plus-one-counter]
  payoffs: [proliferate, counters-matter]
  weight: 2
- id: tribal
  rule: same-creature-subtype   # computed, not listed
  weight: 1
```

**Scoring.** A card's synergy score sums the weights of every enabler-payoff link it has with the rest of the deck, scaled so a 100-card and a 60-card deck compare fairly. Commander Spellbook combos add a large fixed bonus, and links to the commander count double. EDHREC lift can be shown alongside as a separate "community" signal, never mixed into our score.

```latex
S(c) = \frac{1}{N-1} \sum_{d \neq c} \big( w(c,d) \cdot m(d) \big) + B_{\text{combo}}(c)
```

Here w(c, d) is the summed weight of links between cards c and d, m(d) is 2 when d is the commander and 1 otherwise, and N is the deck size. The same links draw the synergy graph and explain each score in plain words.

## LLM card role and fit

Use the LLM in two places: once per card, the first time that card appears in an imported deck, to label what it does; and once per deck, live, to explain the deck's plan and judge each card's fit. Card labels are stored, so each card is analysed only once and the live part stays small.

**1. Per-card analysis (only for cards in imported decks).** When a deck is imported, send only its cards that have no stored analysis yet (oracle text, type line and Oracle Tags) in one request, and store each result by oracle\_id so no card is analysed twice. The [Claude Message Batches API](https://docs.anthropic.com/en/docs/build-with-claude/batch-processing) (half price, but results can take hours) is optional, for pre-loading the most-played cards before launch. The model returns structured JSON: functional categories, mechanics it enables, mechanics it pays off, the typical roles (ramp, engine, finisher, interaction) and a one-line plain summary. It starts from the regex and Oracle Tags baseline and can correct those tags or add ones the rules miss.

| Model (list price per 1M tokens in / out) | Per new card | 100-card deck, no cards stored yet |
| --- | --- | --- |
| Claude Haiku 4.5 ($1 / $5) | about $0.002 | about $0.20 |
| Claude Sonnet 5.5 ($2 / $10) | about $0.004 | about $0.40 |
| Claude Opus 5.5 ($4 / $20) | about $0.008 | about $0.80 |

Estimates assume about 700 input and 250 output tokens per card at Anthropic's list rates. Stored cards cost nothing, so a deck's cost falls as more decks are imported: staples like Sol Ring are paid for once. A 200-card test set graded by hand should decide which model is accurate enough.

**2. Per-deck review (live, on request).** Send the commander, the decklist with each card's precomputed categories and synergy links, and the score table. Ask for the deck's game plan, each card's role in that plan, the weakest fits with reasons, and missing categories (for example "only 6 ramp pieces"). A 100-card deck is roughly 15,000 input and 4,000 output tokens, which is about $0.14 on Claude Opus 5.5 or $0.07 on Claude Sonnet 5.5. Cache the result against a hash of the decklist so re-opening a deck costs nothing.

**Guardrails.**

- Card text always comes from our database, never from the model's memory, so new cards are handled correctly.
- Every card name the model returns is checked against the deck before display.
- The score itself stays deterministic; the LLM explains and suggests but does not set the number.
- For personal use, live LLM cost is just Donovan's own Claude API usage, so a monthly spend limit on the API key is enough. How to pay for reviews only matters if the app ever goes public.

## Architecture options

Decided: option A, a web app with its own API and database, run on Donovan's own machine with Docker and Docker Compose. The app is for personal use for now, so public hosting and monetisation are on the backburner. A separate API still keeps the card data, the rules file and the Claude API key in one place, and the same containers can be hosted later without a rewrite. The two alternatives are kept below for reference; each loses something we need.

| Option | How it works | Gains | Loses |
| --- | --- | --- | --- |
| **A. Web app + API + Postgres (chosen)** | React or Next.js front end, a small Node or Python API, Postgres and a scheduled import job, each in its own container under Docker Compose | One place to update data and rules, the LLM key stays in the API container, and it can move to a host later unchanged | Needs Docker installed on the local machine |
| B. Browser-only app | Trimmed card data shipped as static files, parsing and scoring in the browser, one serverless function for the LLM | Near-free hosting, works offline after first load | Large first download, harder to update rules, no saved decks without adding a backend anyway |
| C. Desktop app (Tauri or Electron) | Local SQLite copy of the card data on the user's machine | Fully offline, fast | Installers per platform, no sharing, users must download data updates |

*Diagram: Weekly imports fill the database; the live app labels, scores and explains (recommended architecture · 3 sources, weekly pipeline, live app)*

The import job runs weekly. The live app parses a deck, reads the stored card data, labels any cards it has not seen before, scores the deck with the curated rules, and calls Claude when the user asks for a review.

**Local deployment.** One `docker compose up` starts four services on Donovan's PC:

- **web**: the React front end, the only port opened to the browser.
- **api**: parsing, scoring and Claude calls. It reads the Claude API key from a local `.env` file that stays out of git.
- **db**: Postgres, with its data on a named volume so card data and saved decks survive restarts and rebuilds.
- **importer**: the Scryfall ingest job, run on a schedule or by hand with `docker compose run importer`. It writes to the db service. Today's `scryfall_ingest.py` writes SQLite, so it needs a Postgres target before it moves into this container.

Card images are cached on a second named volume the first time a deck needs them.

## Open questions and next steps

All three decisions that shape the first build are now settled or deferred; the rest can follow from a working prototype.

- [ ] Commander only, or 60-card formats too? Commander gets combos, EDHREC data and commander-weighted scoring; other formats need sideboard handling and a different category set. Decided: Commander only.
- [x] Free with donations, or bring-your-own API key for LLM reviews? Deferred: the app is for personal use for now, so monetisation is on the backburner.
- [x] Seed mechanics from regex plus Oracle Tags first, or run Claude labelling of decklist cards from day one? Decided: regex plus Oracle Tags is the baseline. When Claude reads each card in an imported deck, it can fix wrong tags or add new ones on top of that baseline.
- [ ] Prototype the importer: load Oracle Cards, Default Cards and Oracle Tags into SQLite and parse five real exports from Moxfield and Archidekt.
- [ ] Draft the first 30 mechanics in the rules file and test scores on three known decks (an aristocrats, a +1/+1 counters and a tribal deck).
- [ ] Run the 200-card labelling test to pick the per-card model.

## Sources

- [Scryfall bulk data](https://scryfall.com/docs/api/bulk-data), [API guidelines](https://scryfall.com/docs/api), [card images](https://scryfall.com/docs/api/images), [Tagger tags](https://scryfall.com/docs/tagger-tags), [Oracle Tags API](https://scryfall.com/docs/api/tags)
- [MTGJSON downloads](https://mtgjson.com/downloads/all-files/)
- [Commander Spellbook backend](https://github.com/SpaceCowMedia/commander-spellbook-backend) and [API docs](https://spacecowmedia.github.io/commander-spellbook-backend/api.html)
- [Wizards Fan Content Policy](https://company.wizards.com/en/legal/fancontentpolicy)
- [Scrytics export formats](https://scrytics.com/blog/mtg-collection-import-export), [ManaBox import and export](https://manabox.app/guides/decks/import-export/)
- [Cockatrice Oracle Tags change](https://github.com/Cockatrice/Cockatrice/pull/7337)
- Deckbuilder research write-up in this project: research/deckbuilder-research.md
