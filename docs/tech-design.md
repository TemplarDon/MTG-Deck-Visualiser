# Technical design

Section 1 is the architecture today. Sections 2 to 5 are history: the improvements and MVP3 and MVP4 designs proposed on 2026-12-13. For how the code is organised, read the [developer guide](developer-guide.md) first.

## 1. Current architecture

```mermaid
flowchart LR
  B[Browser] --> W[web-app :3000]
  W --> H[hub-api-server :8000]
  H --> I[deck-import-service]
  H --> C[cards-database]
  H --> A[deck-analysis-service]
  H --> G[card-data-ingest-service]
  H --> L[ai-gateway-service]
  L -- ai-ready --> H
  L -- deck chat --> A
  G -- rebuild tags --> A
  I --> AR[Archidekt]
  G --> SF[Scryfall and Commander Spellbook]
  L --> LLM[LLM provider]
  C & A & G & H & L & I --> DB[(Postgres)]
```

| Service | Language | Owns | Reads |
| --- | --- | --- | --- |
| `hub-api-server` | Go | `app`: decks, versions, intent, imports, settings | |
| `cards-database` | Go | | `card` |
| `deck-import-service` | Go | `importer`: fetched responses | |
| `card-data-ingest-service` | Python | `card`, `ingest` | |
| `deck-analysis-service` | Python | `analysis`: tags, stored results | `card`, `llm.card_llm_tags` |
| `ai-gateway-service` | Python | `llm`: card results, reviews, notes, keyword proposals, jobs, usage, chats | `card`, `analysis.card_mechanics` |

**Import flow.** The hub asks the import service for a normalised deck, matches names through the cards database, asks you about anything unclear, saves a deck version, runs the analysis, then queues the AI card check. When that finishes, the gateway calls the hub, which analyses again and queues the summary review.

**Analysis.** Regex, Scryfall Oracle Tags and card types give each card keywords with an enabler or payoff role (70 keywords, 98 pairs). AI answers add or remove keywords. Pairs of keywords create links between cards, which drive themes, Focus, Balance, the suggestions and part of the power score. Bracket and power are rules, not AI.

**What works well and should stay:** contracts first with generated clients, one database role per service, pure functions for the analysis, rules as data in `config/rules/`, and AI that is optional.

## 2. Improvements to the current design

> **History, sections 2 to 5.** Written on 2026-12-13. Most of it was built, some of it differently: see the post-mortems for [MVP3](archive/mvp3-post-mortem.md) and [MVP4](archive/mvp4-post-mortem.md). What is still open is in the [developer guide](developer-guide.md), section 9.

In the order they are worth doing. Numbers refer to [the code review](archive/code-review.md).

1. **One analysis version** (finding 1). Do this before any MVP3 tuning.
2. **Protect the local API** (finding 3).
3. **Backups and a single test command** (finding 7, test gaps).
4. **A proper job runner in the AI gateway** (finding 4): retries, attempt limit, de-duplication, and two lanes so a long card check never blocks an interactive request. MVP4 needs the second lane.
5. **Cut the two loops.** The gateway reads the analysis service's tables and calls back into the hub; the analysis service reads the gateway's tables. For a personal app this is acceptable. If you change it, have the hub pass baseline tags into the job and AI tags into the analysis request, so each schema has one reader.
6. **Send the request id downstream** and use structured logging in Python (finding 9).

Not recommended: a message broker, a separate vector database, or splitting services further. Nothing here needs them.

## 3. MVP3

### 3.1 Synergy pair strength

Today every link counts 1. Give each link a strength from 0 to 1, and each card pair the combined strength of its links.

**Per relation, in `keywords.yaml`:**

```yaml
relations:
  - { a: sac_outlet, b: death_trigger, weight: 0.9, direction: a_enables_b }
  - { a: tokens, b: tokens, weight: 0.3, direction: shared }
```

**Link strength** = relation weight × role fit × rarity × confidence.

| Factor | Meaning | Suggested values |
| --- | --- | --- |
| Role fit | Enabler meets payoff, versus two of the same | 1.0, or 0.2 for same role |
| Rarity | A keyword half the deck has says less | `1 / log2(1 + holders)` |
| Confidence | Where the tag came from | regex or Oracle Tag 0.8, both or AI-confirmed 1.0, type line 0.5 |

**Pair strength** = `1 - product(1 - link strength)`, so several weak links add up without exceeding 1. A known Commander Spellbook combo sets a floor of 0.9.

The analysis result gains `strength` and `reasons` on each edge, so the UI can set line thickness and explain it. Card score becomes the sum of its pair strengths, relative to the best card.

**Calibrate, don't guess:** cards that appear together in Spellbook combos should rank above random pairs. Keep a small set of pairs you judge strong or weak as a test.

### 3.2 More import sites

Give the import service one adapter per site, behind one interface: recognise the URL, fetch, map to a normalised deck.

- **Start with pasted text** (`1 Sol Ring`, with commander and sideboard headings). It works for every site and needs no permission.
- **Then site adapters.** Moxfield publishes no open developer API that I could find, and third-party tools report that their imports can be blocked ([one example](https://tablecommander.com/import-mtg-decks), indirect evidence only). Check Moxfield's FAQ or ask them before building against it. Check each other site's terms the same way.
- Keep saved sample responses per site as tests, so a format change fails clearly.
- Before adding sites: make `(source_site, source_deck_id)` unique and keep user choices across reimports (finding 5).

### 3.3 Power weight tuning

The weights and bands are already in `power-weights.yaml`. What is missing is a fast loop:

1. Include the weights in the analysis version, so edits take effect.
2. Add a dry run to the analysis service: analyse with given weights, store nothing.
3. Add a tuning page: sliders, every saved deck's sub-scores and total before and after, and a save button.
4. Let you record the score you expect for each deck. Show the error against those.

The bracket clamp hides differences inside a bracket. Show the unclamped score while tuning. Do not fit weights automatically with only a handful of decks.

### 3.4 LLM-created tags

Today the AI can only choose from the 70 keywords. Letting it invent tags directly would fill the list with near-duplicates and change results unpredictably. Use proposals that you approve.

1. A job asks the model, for one deck, which interactions the current keywords miss. It returns a name, definition, example cards with roles, and suggested pairs.
2. Proposals go to `llm.tag_proposals` with status `proposed`. Names close to existing keywords are flagged.
3. You approve, edit, merge or reject them in the app.
4. Approved tags go into the database as an overlay on `keywords.yaml`, owned by the analysis service. The file stays the curated core.
5. The overlay is part of the analysis version, and card checks for the new tag are queued.

### Suggested order

Analysis version → pair strength → power tuning → pasted import and site adapters → tag proposals.

## 4. MVP4

### 4.1 Card recommendations

Let code find candidates and the model only rank and explain them. That keeps suggestions legal and real.

1. **Filter:** colour identity, Commander legality, not already in the deck, your bracket limits.
2. **Score:** pair strength against the deck's main themes, gaps in health checks (ramp, draw, removal), and combos that need one more card.
3. **Explain:** send the top 30 to the model with the deck summary. It returns a shortlist with reasons and may only name cards from that list.
4. **Cuts:** pair each suggestion with the weakest card of the same role.

This needs a search endpoint on the cards database, filtered by colour identity and keyword, and baseline tags for all cards, which already exist. Popularity data would improve ranking, but check the source's terms first.

### 4.2 Theory-crafting chat

```mermaid
flowchart LR
  U[Chat panel] --> H[hub] --> L[ai-gateway]
  L <--> M[model]
  L -- tool calls --> C[search cards]
  L -- tool calls --> A[what-if analysis]
```

- **Read-only tools:** search cards, card details and rulings, current analysis, combos, and `what_if(add, remove)`, which analyses a changed list without saving it.
- **You apply changes.** The model proposes swaps; a button creates a new deck version.
- **Streaming** replies with server-sent events through the hub and web app.
- **Storage:** conversations and messages tied to a deck version.
- **Cost:** per-conversation token limit and a visible running total. There is no spending cap today, and chat is where one starts to matter.
- **Safety:** card text and imported deck names are untrusted input to the model. Read-only tools keep the damage small.
- **Provider:** check that the configured provider and models support tool calling and streaming before building.

Needs the second job lane (section 2, item 4) and the API protections (finding 3).

## 5. Decisions for you

| Question | Recommendation |
| --- | --- |
| Should AI-proposed tags ever apply without approval? | No |
| Pasted-text import before site adapters? | Yes |
| Should two cards with the same role ever link? | Yes, weakly |
| Add a monthly AI spending cap with chat? | Yes |
