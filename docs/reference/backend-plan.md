# MTG Deck Visualiser: backend implementation plan

Written 2026-12-10. Live, editable version (with the architecture diagram): https://claude.ai/artifact/DHXeYj6ZaajzHaksPNJSHR. This file is a copy; the doc is the source of truth.

## Summary

The backend is six small services plus one Postgres database, all started by one `docker compose up` on Donovan's Windows PC. The main API server is written in Go, and so are the services that have no reason to be Python. Only `ingest` and `analysis` stay in Python: `ingest` reuses the working Scryfall script, and `analysis` relies on Python's graph and text tooling. Each service owns its own Postgres schema, they talk over plain HTTP on the Compose network, and background work runs through a jobs table in Postgres. There is no Kubernetes, Redis or message broker: one user and a weekly data load don't need them.

| # | Area | Docker service | Language | What it does |
| --- | --- | --- | --- | --- |
| 1 | Data Ingestion | `ingest` | Python | Weekly download of Scryfall, Oracle Tags and Commander Spellbook data into Postgres |
| 2 | Card Database Service | `carddb` | Go | Read API over the card data: lookup, search, name resolution, combo matching |
| 3 | App Service (REST API) | `api` | Go | The only service the web app calls. Owns decks, imports, settings and jobs |
| 4a | Deck import / link fetcher | `importer` | Go | Fetches deck links (Archidekt, Moxfield…) and parses text/CSV into one deck shape |
| 4b | Tagging, synergy and bracket engine | `analysis` | Python | Mechanic tags, enabler/payoff synergy, keyword map, themes, bracket and power level |
| 4c | LLM analysis worker | `llm-worker` | Go | Claude reads every card in each imported deck to fix and add tags (cached by oracle_id), then writes a review of the whole deck (cached by decklist hash) |
| | Database | `db` | | Postgres 16, one schema per service |
| | Web app | `web` | TypeScript | Next.js UI, built in the parallel UI work; calls `api` only |

**Why two languages.** Go gives the API and the I/O-bound services small static binaries, fast start-up and strong typing. Python stays where it saves real work: the ingest script already runs on the PC, and the analysis engine uses `networkx` and Python regex for theme clustering and rule matching. The two languages share contracts, not code: OpenAPI specs for every HTTP interface and JSON Schemas for job payloads, kept in one `contracts/` folder.

**Guiding rules.** Every service is small enough to read in an afternoon. A service writes only its own schema. Everything the UI shows is computed deterministically first; the LLM only adds to it. Each piece can be built and tested on its own, which is the real payoff of splitting it up for a one-person project.

## Architecture overview

```
                 web (Next.js UI)
                       |  REST /api/v1 + SSE
                 api (App Service)
                       |  HTTP calls + jobs in ops.jobs
   +---------+---------+----------+-----------+------------+
 ingest*   carddb   analysis   importer*   llm-worker*
   +---------+---------+----------+-----------+------------+
                       |
     db: Postgres 16 (card, ingest, importer, app, ops, analysis, llm)

 * calls the internet (Scryfall + Spellbook, deck sites, Anthropic API)
 ingest and analysis are Python; api, carddb, importer, llm-worker are Go
```

The web app talks only to `api`. `api` calls the other services over HTTP for quick work and drops slow work (LLM calls, re-analysis, ingest) into the `ops.jobs` table, which the workers pick up. Only `ingest`, `importer` and `llm-worker` reach the internet; everything else stays on the Compose network, and only `api` and `web` are published, on `127.0.0.1`.

## 1. Data Ingestion (`ingest`)

The ingest service turns the existing `pipeline/scryfall_ingest.py` into a scheduled worker that writes Postgres instead of SQLite. It runs on Donovan's PC because the cloud is blocked from Scryfall.

**Responsibilities**

- Download the weekly sources: Scryfall bulk (Oracle Cards, Default Cards, Rulings), Scryfall Oracle Tags bulk, and Commander Spellbook `variants.json`. One request per file, honest User-Agent, skip a download when the source's `updated_at` hasn't changed.
- Load into staging tables, validate (more than 25,000 cards, no null oracle_id, Game Changer count within a sane range), then swap staging into the live `card` schema in one transaction. A failed run leaves last week's data untouched.
- Store Scryfall's `game_changer` boolean (new column; the script skips it today).
- Keep excluding art-series and helper cards, and keep the name index the parser uses for ambiguity (15 ambiguous names today).
- After a successful swap, enqueue `tags.rebuild_baseline` for the analysis service and record the new data version.

**Data owned.** Schema `ingest`: `ingest_runs` (source, bulk `updated_at`, record counts, status, duration, error) and the raw file cache on a Docker volume (`/data/bulk`). It also is the only writer of the `card` schema, which `carddb` serves.

**Interfaces**

- CLI: `python -m ingest run [--source scryfall|tags|spellbook|all] [--force]` and `python -m ingest verify`.
- Schedule: an in-process scheduler (APScheduler) runs `all` every Monday 04:00 local time, plus a catch-up run at start-up if the last success is older than 7 days (the PC may be off on Monday).
- Internal HTTP: `POST /runs` (start a run), `GET /runs/latest`, `GET /health`. The API proxies these for a "Refresh card data" button.

**Tech.** Python 3.12, `httpx`, `ijson` for streaming the 400 MB JSON, `psycopg` 3 with `COPY` for fast bulk loads, APScheduler.

**Docker service.** `ingest`, volume `bulk-cache`, depends on `db`. Expected run: about 1 to 2 minutes (the SQLite version took about 40 s; `COPY` into Postgres should be similar).

## 2. Card Database Service (`carddb`)

The card database service is the single read API over all card data, so no other service needs to know how Scryfall or Spellbook data is laid out.

**Responsibilities**

- Look up cards by oracle_id, printing (scryfall_id), or set + collector number.
- Resolve imported card references in bulk, with the agreed order: scryfall_id if the site gave one, then set + number (including The List numbers like `RNA-57`), then exact name, then Commander-legal printing; anything still ambiguous is returned as a choice for the user.
- Search (name, type, colour identity, oracle text) for the Card insight page and "add card" flows. Postgres full-text plus `pg_trgm` for fuzzy names.
- Match combos: given a deck's oracle_ids, return every Spellbook variant whose cards are all present, with card count, bracket tag and results.
- Report the current data version (bulk dates per source) so analysis results can be marked stale after a refresh.

**Data owned (read side).** Schema `card`, written only by `ingest`: `cards`, `printings`, `card_names`, `oracle_tags`, `card_oracle_tags`, `rulings`, `combos`, `combo_cards`, `data_versions`. Details are in the Data model section.

**Internal endpoints**

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/cards/{oracle_id}` | Full card: faces, text, colour identity, legality, `game_changer`, images, Oracle Tags |
| POST | `/cards/batch` | Many cards by oracle_id (a whole deck in one call) |
| POST | `/resolve` | List of `CardRef` in, each one `resolved`, `ambiguous` (with candidates) or `not_found` out |
| GET | `/cards/search?q=&ci=&type=&limit=` | Search for UI pickers |
| GET | `/printings/{scryfall_id}` | One printing (art, set, number) |
| POST | `/combos/match` | oracle_ids in, matching Spellbook combos out |
| GET | `/cards/{oracle_id}/rulings` | Rulings for Card insight |
| GET | `/meta/versions` | Data versions per source |

**Tech.** Go, standard `net/http` router, `pgx` v5 with `sqlc` for typed read-only queries, handlers generated from its OpenAPI spec with `oapi-codegen`. Responses for a whole deck stay under about 50 ms on local Postgres, so no cache layer is planned.

**Docker service.** `carddb`, port 8002 internal only, read-only database role on `card`.

## 3. App Service, REST API (`api`)

The App Service is the only backend the web app talks to. It owns the user's decks and orchestrates the other services, so the UI never needs to know they exist.

**Responsibilities**

- Serve one REST API, shaped around the five UI pages, under `/api/v1`, with an OpenAPI spec the web app generates its TypeScript client from.
- Own decks: create, rename, delete, versions (a new version on every re-import or edit), target bracket and intent answers.
- Run the import flow end to end: call `importer`, then `carddb /resolve`, pause for user choices (ambiguous names, missing commander), then save the deck and queue the deterministic analysis, the Claude card pass and the Claude deck review.
- Own the jobs table and push job progress to the browser over Server-Sent Events.
- Own app settings, such as the extra-turn threshold (default 2), LLM on/off, the model for each AI task and a monthly LLM spend cap.
- No login: it binds to `localhost` only. A single `APP_TOKEN` header can be added later if it ever leaves the PC.

**Data owned.** Schema `app`: `decks`, `deck_versions`, `deck_cards`, `deck_intent`, `imports`, `settings`. Schema `ops`: `jobs`.

**Endpoints by UI page**

| Page | Method | Path | Returns / does |
| --- | --- | --- | --- |
| My decks | GET | `/decks` | List with commander art, colour identity, bracket, power, last import, stale flag |
| My decks | PATCH, DELETE | `/decks/{id}` | Rename, set target bracket, delete |
| Import | GET | `/import/sources` | Supported sites and per-site "how to export" text for the paste fallback |
| Import | POST | `/imports` | `{url}` or `{text}` or `{csv}`; starts an import, returns `import_id` |
| Import | GET | `/imports/{id}` | Status: `fetching`, `needs_input` (ambiguous cards, commander pick, fetch failed with fallback hint), `done`, `failed` |
| Import | POST | `/imports/{id}/answers` | User's picks for ambiguous cards and commander; finishes the import |
| Import | POST | `/decks/{id}/reimport` | Fetch the same link again and save a new version |
| Deck overview | GET | `/decks/{id}` | Header, cards by type, mana curve, colour pips, land count, health checks |
| Deck overview | GET | `/decks/{id}/bracket` | Estimated and declared bracket, reasons with cards, unknowns |
| Deck overview | GET | `/decks/{id}/power` | Score, band, six sub-scores with drivers |
| Deck overview | PUT | `/decks/{id}/intent` | The four intent-check answers; re-scores bracket and power |
| Synergy workspace | GET | `/decks/{id}/synergy/graph?focus={oracle_id}&depth=1` | Focus graph: nodes, enabler-to-payoff edges with the rule that links them |
| Synergy workspace | GET | `/decks/{id}/synergy/keywords` | Keyword map: each keyword with enabler and payoff counts and cards |
| Synergy workspace | GET | `/decks/{id}/synergy/themes` | Themes with their cards, strength and gaps |
| Card insight | GET | `/decks/{id}/cards/{oracle_id}` | The card in this deck: tags with source (regex, Oracle Tag, LLM), synergy partners, combos, bracket flags |
| Card insight | GET | `/cards/{oracle_id}` and `/cards/search` | Card outside a deck (proxied to `carddb`) |
| Deck review | POST, GET | `/decks/{id}/review` | Read the Claude deck review (made automatically on import, with status while it runs); POST with deep set to true asks for the Sonnet deep review |
| System | GET | `/system/status` | Card data dates, last ingest, queue depth, LLM spend this month |
| System | POST | `/system/ingest` | "Refresh card data now" |
| System | GET, PUT | `/settings` | App settings |
| System | GET | `/jobs/{id}` and `/events` (SSE) | Job state and live updates |

**Tech.** Go (current stable release).

- Routing: the standard library's `net/http` with method and path patterns; `chi` only if middleware grows.
- Database: `pgx` v5 with `sqlc`, which generates typed Go code from plain SQL. `goose` migrations for the `app` and `ops` schemas.
- Contract first: the OpenAPI spec in `contracts/api.yaml` is the source; `oapi-codegen` generates the Go server interfaces, and the web app generates its TypeScript client from the same file, so they can't drift. Clients for `carddb`, `importer` and `analysis` are generated from their specs the same way.
- SSE: a flushed `text/event-stream` response from the standard library, fed by a `pgx` `LISTEN` connection.
- Jobs: a small Go package for enqueue and status, using the shared `ops.jobs` table and the JSON Schemas for payloads.
- Logging: `log/slog` JSON output with the request id.
- Image: one static binary in a distroless image.

**Docker service.** `api`, port 8000 published to `127.0.0.1` only; `web` reaches it through Next.js rewrites.

## 4. Other systems

Three more services hold the logic that changes most often, so each can be rebuilt and re-run without touching decks or card data. Bracket and power scoring live inside the analysis service because they read the same tags and combos as synergy; splitting them out would add a network hop and nothing else.

### 4a. Deck import and link fetcher (`importer`)

**Responsibilities.** Turn a URL or pasted text into one normalised deck: `{source, source_url, name, commanders[], main[], maybe[]}`, where each entry is a `CardRef {qty, name, set?, collector_number?, scryfall_id?, foil?, site_tags?}`. It does not look up cards; that is `carddb`'s job.

- URL router: match host and pattern, pull out the deck id, pick an adapter.
- Adapters, in build order: Archidekt (`/api/decks/{id}/`, low risk), Moxfield (`api2.moxfield.com/v3/decks/all/{id}`, only with an approved User-Agent, otherwise the paste fallback), TappedOut (`?fmt=csv`), Deckstats (`?export_txt=1`), MTGGoldfish (optional).
- Parsers: the sectioned text export (`Commander` / `Mainboard` / `Maybeboard`, `1x Name (set) number`) and the headerless `qty,name` CSV with quoted names. Double-faced names (`A // B`) are kept whole.
- Polite fetching: one request per import, 10 s timeout, no retry loop, no spoofed User-Agent, no headless scraping. Private decks and any failure return `fallback: {site, instructions}` so the UI can switch to paste.

**Data owned.** Schema `importer`: `fetch_cache` (url, fetched_at, status, raw body) kept 30 days, which makes parser bugs easy to replay.

**Endpoints.** `POST /fetch {url}`, `POST /parse {format: text|csv, body}`, `GET /sources`, `GET /health`.

**Tech and service.** Go: `net/http` client with a 10 s timeout, `encoding/json` and `encoding/csv` for the parsers, one adapter per site behind a small interface, table tests with the saved samples. Service `importer`, the only service besides `ingest` and `llm-worker` that needs internet access.

### 4b. Tagging, synergy and bracket engine (`analysis`)

**Responsibilities**

- Baseline tags for every card: run the fixed keyword rules file (YAML in the repo) as regex over Oracle text, and map Scryfall Oracle Tags to the same mechanic keywords. Each tag carries a role (`enabler` or `payoff`) and a source. Rebuilt after each ingest (34.6k cards, a few seconds).
- Effective tags per card: baseline, plus LLM additions, minus LLM removals. The UI shows the source of every tag.
- Deck analysis for a deck version: synergy edges (enabler to payoff through a rule), the focus graph, the keyword map, themes and their gaps, health checks, curve and colour stats.
- Bracket: highest floor from Game Changers, mass land denial, extra turns (threshold from settings, default 2), two-card combos with Spellbook tags, legality. Auto estimate capped at 4; intent answers can raise it, never lower a hard floor.
- Power level: six weighted sub-scores (speed, consistency, interaction, win power, mana base, resilience) clamped to the bracket's band. Weights live in a config file.
- Stamp each result with `rules_version` and `data_version`, so the API can show "out of date, re-analyse" after a rules change or a new ingest.

**Data owned.** Schema `analysis`: `mechanic_rules` (loaded copy of the rules file), `card_mechanics` (baseline), `deck_analysis` (results as JSON per deck version).

**Endpoints.** `POST /analyse {deck_version_id}` (sync, under 1 s for 100 cards), `GET /analysis/{deck_version_id}`, `GET /cards/{oracle_id}/tags`, `POST /tags/rebuild`. Also consumes the `deck.analyse` and `tags.rebuild_baseline` jobs.

**Tech and service.** Python 3.12, FastAPI, `networkx` for graph work and theme clustering, Pydantic models generated from the shared JSON Schemas. Service `analysis`, no internet access. It reads the `card` schema directly through a read-only role, because regex over every card through HTTP would be slow for no gain; this is the one deliberate shortcut.

### 4c. LLM analysis worker (`llm-worker`)

**Where Claude adds understanding.** Claude works on every imported deck in two passes, on top of the deterministic results and never instead of them:

| Pass | Model | What Claude reads | What it adds | Runs | Cached by |
| --- | --- | --- | --- | --- | --- |
| 1. Card pass | Claude Haiku 5.5 (cheapest), low effort | Every card in the decklist (commander and main; maybe-board optional): name, type line, Oracle text and the regex + Oracle Tags baseline. Nothing else | Confirms, removes or adds tags from the fixed keyword list only, with enabler/payoff role, a reason of 15 words or fewer and a high/low confidence | Automatically on every import, for each card whose oracle_id it hasn't seen before | `oracle_id` + Oracle text hash + prompt version, shared by all decks |
| 1b. Escalation | Claude Sonnet 5.5 | Only the cards Haiku marked low confidence, or whose answer failed validation | A second opinion on those cards, same narrow task and schema | Automatically, usually a handful of cards per new deck | Same as pass 1 |
| 2. Deck review | Claude Haiku 5.5 for the automatic summary; Claude Sonnet 5.5 for an optional deep review | The decklist plus the deterministic analysis (synergy, themes, bracket, power, health checks) | Summary: game plan, how the themes fit, top engines and combos, three weak spots. Deep review adds card-by-card cut and add suggestions toward the target bracket | Summary automatically after pass 1 and re-analysis; deep review only when the user clicks for it | Decklist hash (commander + main) + prompt version + review level |

A card that already has Scryfall data and Oracle Tags still goes through pass 1: the baseline is the starting point Claude checks, not a reason to skip the card. The only limit is scope: Claude never reads cards outside imported decklists.

**Responsibilities**

- **Card pass (`llm.card_tags`):** take every card in the new deck version, drop the ones whose oracle_id already has a current result, and send the rest to Haiku in batches of about 25. Validate every answer against the schema and the tag list; a card with low confidence or an invalid answer goes to the escalation batch for Sonnet.
- **Deck review (`llm.deck_review`):** queued automatically once the card pass and the re-analysis of that version are done, at the summary level on Haiku. If the same decklist hash already has a summary, nothing is sent. A "Deep review" button queues the Sonnet level on demand.
- **Order and fallback:** the Deck overview shows deterministic results straight away; the card tags and the review appear as each pass lands (pushed over SSE). If Claude is off, over budget or failing, the deck still works and the review panel says why.
- **Cost guard:** log tokens and cost per call and per model; when the monthly cap is reached, pause new jobs as `paused_budget`. Escalation and deep reviews stop first at 80% of the cap, so the cheap passes keep running longest.
- When a card pass finishes, queue `deck.analyse` with `then_review = true`, so analysis queues the summary after it re-scores with the new tags.
- Model ids live in settings (`card_model`, `escalation_model`, `review_model`, `deep_review_model`), so a model can be swapped without code changes.

**Prompts are small and narrow.** Each prompt does one job with a fixed output shape:

- **Card pass system prompt (cached):** "You check mechanic tags for Magic: The Gathering cards played in Commander. For each card, say which baseline tags are correct, which are wrong, and which tags from the list below are missing. Use only tag ids from the list. Role is enabler (makes the resource or event happen) or payoff (benefits when it happens). Mark confidence low when the card's text is ambiguous for a tag." Then the fixed tag list: one line per tag with id, name and a one-sentence definition.
- **Card pass user message:** a compact JSON array, one object per card: `{oracle_id, name, type_line, oracle_text, baseline: [{tag, role, source}]}`. No images, rulings, prices or flavour text.
- **Card pass output:** structured output with the tag id as an enum built from the rules file: `{cards: [{oracle_id, confirm: [tag], remove: [tag], add: [{tag, role, reason}], confidence: high|low}]}`.
- **Review prompt:** "Explain this Commander deck to its owner using only the analysis provided. Do not recount numbers that are not in the analysis." Input is the analysis JSON and the card names grouped by role; output is a fixed set of short sections.

**Expected cost (approximate, list prices: Haiku 5.5 US$0.10 / US$0.50 and Sonnet 5.5 US$2 / US$10 per million input / output tokens).**

| Event | Calls | Approximate cost |
| --- | --- | --- |
| Brand-new 100-card deck: card pass + escalation + summary | 4 Haiku card batches, 1 Sonnet escalation batch (about 10 cards), 1 Haiku summary | US$0.05 to 0.10 |
| Re-import with 5 changed cards | 1 Haiku card batch, 1 Haiku summary | under US$0.01 |
| Unchanged re-import | none | US$0 |
| Deep review (on demand) | 1 Sonnet call | about US$0.10 |

These are estimates from typical Oracle text lengths, to be replaced with measured numbers from `llm_usage` after M5. No Opus model is used anywhere in the plan.

**Data owned.** Schema `llm`: `card_llm_tags` (oracle_id, oracle_text_hash, model, prompt_version, adds, removes, reasons), `deck_reviews` (decklist_hash, model, prompt_version, review), `llm_usage`.

**Interfaces.** No public endpoints beyond `GET /health`; it only takes `llm.card_tags` and `llm.deck_review` jobs.

**Tech and service.** Go with the official Anthropic Go SDK (`github.com/anthropics/anthropic-sdk-go`). Models `claude-haiku-5-5` for the card pass and the summary review, `claude-sonnet-5-5` for escalation and the deep review, both set in settings. Structured outputs for every tag answer, prompt caching on the card-pass system prompt. Service `llm-worker`, key from `ANTHROPIC_API_KEY` in a git-ignored `.env`. With no key set, the app still works and the LLM features show as off.

## Data model

One Postgres 16 database with one schema and one database role per service. A service writes only its own schema; the only cross-schema reads are `carddb` and `analysis` reading `card`, both read-only. `oracle_id` is the key that ties everything together, because tags, LLM results and combos are about the card, not the printing.

| Schema | Table | Key columns | Written by |
| --- | --- | --- | --- |
| card | `cards` | `oracle_id` PK, name, layout, faces (JSONB), mana_cost, cmc, type_line, oracle_text, colors, color_identity, keywords[], legal_commander, `game_changer`, edhrec_rank, image_uris | ingest |
| card | `printings` | `scryfall_id` PK, oracle_id, set_code, collector_number, lang, released_at, image_uris; unique (set_code, collector_number) | ingest |
| card | `card_names` | name, oracle_id, is_exact (face names and alternates for resolution) | ingest |
| card | `oracle_tags` / `card_oracle_tags` | tag id, slug, label / (oracle_id, tag_id) | ingest |
| card | `rulings` | oracle_id, published_at, comment | ingest |
| card | `combos` / `combo_cards` | Spellbook variant id, bracket_tag, card_count, mana_needed, results (JSONB) / (combo_id, oracle_id) | ingest |
| card | `data_versions` | source, bulk_updated_at, loaded_at | ingest |
| ingest | `ingest_runs` | id, source, status, counts, started_at, finished_at, error | ingest |
| importer | `fetch_cache` | url, fetched_at, http_status, body | importer |
| app | `decks` | id, name, source_site, source_url, target_bracket, created_at, updated_at, current_version_id | api |
| app | `deck_versions` | id, deck_id, decklist_hash, created_at, note | api |
| app | `deck_cards` | (version_id, oracle_id, board), scryfall_id, qty; board = commander, main or maybe | api |
| app | `deck_intent` | deck_id, target_bracket, win_turn, is_cedh, combo_timing | api |
| app | `imports` | id, input_kind (url, text, csv), url, raw_input, normalised (JSONB), pending_choices (JSONB), status, deck_id, error | api |
| app | `settings` | key, value (JSONB), e.g. `extra_turn_threshold = 2`, `llm_enabled`, `llm_monthly_cap_usd` | api |
| ops | `jobs` | id, kind, payload (JSONB), status, attempts, run_after, locked_by, result, error, created_at | api creates; workers update |
| analysis | `mechanic_rules` | rules_version, keyword, role, pattern, oracle_tag_map | analysis |
| analysis | `card_mechanics` | (oracle_id, keyword, role), source = regex or oracle_tag, rules_version | analysis |
| analysis | `deck_analysis` | deck_version_id, rules_version, data_version, llm_version, stats, synergy, keyword_map, themes, bracket, power, health (all JSONB), computed_at | analysis |
| llm | `card_llm_tags` | (oracle_id, prompt_version), oracle_text_hash, model, adds, removes, reasons (JSONB), created_at | llm-worker |
| llm | `deck_reviews` | (decklist_hash, prompt_version), model, review (JSONB), created_at | llm-worker |
| llm | `llm_usage` | job_id, model, input_tokens, output_tokens, cache_read_tokens, cost_usd, at | llm-worker |

**Decisions in this model**

- Deck results are stored as JSONB per deck version rather than many normalised tables. They are always read whole by one page and recomputed whole, so this keeps the code small.
- `card_llm_tags` holds one Claude result per card for every card that has appeared in any imported deck, keyed by `oracle_id` and checked against `oracle_text_hash`, so an errata in a weekly ingest re-queues just that card. It also stores Claude's short card note for Card insight.
- `deck_reviews` is keyed by the decklist hash (commander + main, sorted oracle_ids with quantities) and prompt version, so the review is reused for an unchanged re-import and regenerated when the list changes. `deck_analysis.llm_version` records which card results and review a result used.
- Effective tags are computed, not stored: baseline plus LLM adds minus LLM removes. This keeps the three sources visible in Card insight.
- Migrations: one history per schema, owned by the service that writes it. Go services use `goose` (`app`, `ops`, `importer`, `llm`); Python services use Alembic (`card`, `ingest`, `analysis`).

## Communication, jobs and failure handling

Services use two channels: synchronous HTTP for anything under about a second, and a Postgres `ops.jobs` table for anything slower or retryable. A broker such as RabbitMQ or Redis would add a container and a failure mode for a queue that sees a few dozen jobs a day.

**How the job queue works.** A producer inserts a row and runs `NOTIFY jobs`. Each worker loop `LISTEN`s, then claims work with `SELECT … FOR UPDATE SKIP LOCKED`, so two workers never take the same job. Failed jobs retry with backoff (1, 5, 30 minutes, max 3 attempts), then stay `failed` with the error for the System page. A job left `running` for more than 10 minutes is reset at start-up.

| Job kind | Created by | Run by | When |
| --- | --- | --- | --- |
| `tags.rebuild_baseline` | ingest | analysis | After every successful ingest |
| `deck.analyse` | api, llm-worker | analysis | New deck version, intent change, new LLM tags, stale results |
| `llm.card_tags` | api | llm-worker | Every import: all decklist cards that have no current Claude result |
| `llm.deck_review` | analysis, api | llm-worker | Every import, after the card pass and re-analysis (skipped if the decklist hash already has a review); or the user asks to regenerate |
| `ingest.run` | api | ingest | "Refresh card data" button (the weekly schedule runs inside ingest) |

**Import, end to end**

1. The web app posts a link to `api /imports`.
2. `api` calls `importer /fetch`. On failure it stores `needs_input` with the site's paste instructions; the user pastes and the flow continues from step 3 with `/parse`.
3. `api` sends the card refs to `carddb /resolve`.
4. If any card is ambiguous or no commander is marked (the CSV case), the import stops at `needs_input` and the Import page shows the choices. `POST /imports/{id}/answers` resumes it.
5. `api` saves the deck and a new version, then calls `analysis /analyse` directly, so the Deck overview opens with deterministic results right away.
6. `api` queues `llm.card_tags` for every decklist card without a current Claude result. If all cards are already cached, it skips straight to step 8.
7. When the card pass finishes, `deck.analyse` re-runs with the Claude tags and SSE tells the open page to refresh.
8. `analysis` queues `llm.deck_review` (unless that decklist hash already has a review). When it lands, SSE shows the review on the Deck overview.

**Live updates.** The browser keeps one SSE connection to `api /events`. The API relays job changes it hears through `LISTEN`, so the UI never polls.

**Failure rules**

- A service that is down makes its features fail, not the app. `api` returns a clear 503 naming the service, and the page still shows cached results.
- Every service has `/health`; Compose health checks gate start-up order (`db` first, then `carddb` and `analysis`, then `api`).
- Logs are JSON to stdout with a request id passed in an `X-Request-Id` header, so `docker compose logs` can follow one import across services.
- Backups: a nightly `pg_dump` of the `app` and `llm` schemas to the project folder (card data can always be re-downloaded).

## Phased milestones

Each milestone ends with something Donovan can run and click, and the UI can plug into the API from M2 onward. No dates are set; the order is what matters.

1. **M0 Foundations.** Monorepo, `docker-compose.yml` with `db` and empty services (a Go module for `api`, `carddb`, `importer` and `llm-worker`; FastAPI skeletons for `ingest` and `analysis`), the `contracts/` folder, the jobs queue in both languages, migrations, health checks.
   - Done when: `docker compose up` brings everything up healthy on the PC.
2. **M1 Card data.** Port the ingest script to Postgres with `COPY`, add `game_changer`, Oracle Tags and Spellbook `variants.json`, weekly schedule. Build `carddb` lookup, `/resolve` and search.
   - Done when: about 34.6k cards load, 53 Game Changers are flagged, combos are loaded, and both sample decklists resolve with only the known ambiguous names asking.
3. **M2 Import and decks.** `importer` text and CSV parsers, the Archidekt adapter, `api` decks and imports endpoints with the `needs_input` flow, OpenAPI client for the web app.
   - Done when: the Tasha text sample, the CSV sample (with commander pick) and one Archidekt link all import and list on My decks.
4. **M3 Tagging and synergy.** Rules file loader (placeholder rules until the fixed list arrives), baseline tags with Oracle Tag mapping, deck stats, synergy graph, keyword map, themes.
   - Done when: the Deck overview and Synergy workspace pages run on real data.
5. **M4 Bracket and power.** Bracket floors with reasons, intent check, configurable extra-turn threshold, the six power sub-scores and bands.
   - Done when: the sample decks show a bracket with card-level reasons and a power score, and changing intent re-scores.
6. **M5 Claude deck understanding.** The automatic Haiku card pass over every decklist card, with Sonnet escalation for low-confidence cards (cached by oracle_id), the automatic Haiku deck summary on every import, the on-demand Sonnet deep review (cached by decklist hash), the import chain from step 6 to 8, spend cap and usage on the System page.
   - Done when: importing the Tasha deck sends all its cards to Claude once and shows a deck review; re-importing it unchanged sends nothing; importing a second deck sends only cards not seen before plus one review; Card insight shows each tag's source and Claude's reason.
7. **M6 More sites and hardening.** Moxfield (if the User-Agent is approved; paste fallback otherwise), TappedOut, Deckstats, nightly backups, re-import and version compare.
   - Done when: a failed link fetch always lands on a working paste screen.

## First build steps

These are the first ten steps of M0 and M1, in order, in `E:\Projects\MTG-Deck-Visualiser`.

- [ ] Create the repo layout: `go/` (one Go module with `cmd/{api,carddb,importer,llmworker}` and shared `internal/` packages), `py/{ingest,analysis}` with a small shared `mtg_common`, `contracts/` (OpenAPI specs, job JSON Schemas), `rules/keywords.yaml`, `web/` (from the UI work), `docker-compose.yml`, `.env.example`, `.gitignore` with `.env` and `data/`.
- [ ] Write `docker-compose.yml` with `db` (postgres:16, volume `pgdata`, port bound to `127.0.0.1`) and an init SQL that creates the schemas and per-service roles.
- [ ] Write `contracts/api.yaml` for the M1 and M2 endpoints and the job payload schemas, and wire up `oapi-codegen` and `sqlc`.
- [ ] Build the Go skeletons (`/health`, config from env, `slog`, `pgx` pool, jobs package) with one multi-stage Dockerfile, and the Python skeletons (python:3.12-slim, `uv`).
- [ ] Add the `card` schema Alembic migration from the Data model table.
- [ ] Port `scryfall_ingest.py` into `py/ingest`: keep download and record parsing, swap SQLite writes for staging tables plus `COPY`, add `game_changer`, then the swap transaction.
- [ ] Add the Spellbook `variants.json` loader and confirm the exact bracket-tag field name in the real file.
- [ ] Add `ingest verify` checks and run the first live ingest on the PC.
- [ ] Build `carddb /cards/{id}`, `/cards/batch` and `/resolve` in Go, with tests that use the two sample decklists.
- [ ] Add the weekly scheduler and the start-up catch-up run.

**Open questions**

- Moxfield link import depends on Moxfield approving a User-Agent; until then Moxfield links use the paste fallback.
- The fixed keyword rules list is still being defined elsewhere; M3 starts with the placeholder rules and swaps the file in later.
- The web app's API calls: this plan assumes Next.js calls `api` through rewrites on the same machine. If the UI work prefers a separate dev server, only CORS settings change.
- Claude spend cap: a default of US$5 a month is assumed. By the estimate in 4c that covers about 50 new decks plus some deep reviews. Donovan can change it in settings.
- A free local model (for example through Ollama) could replace Haiku for the card pass later; the model sits behind one interface, so this is a swap, not a redesign. It isn't planned now because Haiku costs about a cent per deck and needs no GPU.
- Maybe-board cards: the plan leaves them out of the Claude card pass by default, with a setting to include them.
