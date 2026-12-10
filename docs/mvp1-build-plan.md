# MVP1 build plan: parallel Claude Code agents

Written 2026-12-10. Status: **plan only, nothing built yet.**

MVP1 goal: **import a Commander deck from an Archidekt link and see its synergies, bracket and power level, running locally in Docker on Donovan's PC.**

Reference material, all inside this repo so every agent can read it offline:

| File | What it is |
| --- | --- |
| `docs/reference/backend-plan.md` | Full backend plan (source of truth: https://claude.ai/artifact/DHXeYj6ZaajzHaksPNJSHR). MVP1 is a subset; deviations are listed in section 2. |
| `docs/reference/mockups/V4Home.dc.html` | My decks page mockup |
| `docs/reference/mockups/V4Import.dc.html` | Import page mockup (only its Archidekt states are in MVP1) |
| `docs/reference/mockups/V4Deck.dc.html` | Deck overview mockup, with the Bracket and Power tiles and Bracket check panel |
| `docs/reference/mockups/V3Synergy.dc.html` | Synergy workspace mockup (Keyword map, Themes, Focus) |
| `docs/reference/samples/archidekt-deck-29094880.json` | A real Archidekt API response (public Korvold deck), saved 2026-12-10 |
| `docs/reference/samples/spellbook-variant.json` | One real Commander Spellbook variant record |
| `pipeline/scryfall_ingest.py` | The working SQLite ingest script that `ingest` ports to Postgres |

---

## 1. Environment check (Donovan's PC, 2026-12-10)

| Tool | Found | Verdict |
| --- | --- | --- |
| Windows | 11 Pro, build 26300, 31.8 GB RAM, 864 GB free on E: | Fine |
| Git | 2.39.1 (Git for Windows) | Works. Optional update to a current 2.5x release. |
| Docker Desktop | Engine 29.4.3, Compose v5.1.3, Linux containers, running | Fine |
| WSL | 3.0.5, kernel 6.18; only the `docker-desktop` distro is installed | This is Docker Desktop's WSL2 backend, and it is all Docker needs. No Ubuntu distro is required. |
| Go | 1.26.3 windows/amd64 | Fine |
| Python | 3.11.5 (no `py` launcher) | Fine for the old script. The new services run Python 3.12 inside Docker, so the host version doesn't matter for them. |
| Node | 20.10.0, npm 10.3.0, pnpm 11.1.2 | Works for Next.js, but Node 20 reached end of life in April 2026. The `web` container uses Node 24 LTS; installing Node 24 on the host is recommended for running the web dev server outside Docker. |
| VS Code | 1.140.0 | Fine |
| psql | not installed | Not needed; use `docker compose exec db psql`. |

**What's in the folder today**

- `pipeline/scryfall_ingest.py`: the standard-library SQLite ingest script with its `--verify` checks.
- `data/cards.sqlite` (399 MB) and `data/bulk/*.jsonl` (about 115 MB): Scryfall data loaded on 2026-10-03. It holds 34,664 cards and 53 Game Changers (the `game_changer` field is in the raw JSON but not yet a column). 15 full card names are shared by more than one card.
- The folder is **not a git repository** yet. Step 0 makes it one.

**Does Donovan need WSL to open the folder in VS Code?** No. The folder is on the Windows E: drive, so VS Code opens it natively (File > Open Folder, or `code E:\Projects\MTG-Deck-Visualiser`). WSL matters only because Docker Desktop runs its Linux engine in WSL2, and that is already set up and running. Useful VS Code extensions: Go, Python, Docker (Container Tools), ESLint, and PostgreSQL (optional).

**Windows notes every agent must follow**

- Shell commands in briefs use Git Bash syntax (the Claude Code Bash tool). Paths use forward slashes.
- A `.gitattributes` with `* text=auto eol=lf` is committed in step 0, so shell scripts, SQL and Dockerfiles keep LF endings inside Linux containers.
- Python code is run and tested **inside its container** (`docker compose run --rm <svc> ...`), never on the host Python 3.11.
- Go code is built and tested on the host (`go test ./...`) and also inside Docker.
- Large data (bulk files, the 800 MB Spellbook export, Postgres data) lives in **named Docker volumes**, not bind mounts on E:, because Windows-drive bind mounts are slow for big files.

---

## 2. MVP1 scope and deviations from the backend plan

**In:** `db`, `ingest`, `carddb`, `importer` (Archidekt only), `analysis` (rule-based tags, synergy, themes, keyword map, health checks, bracket, power), `api`, `web` (My decks, Import, Deck overview, Synergy workspace).

**Out (MVP2):** `llm-worker`, the Claude card pass and deck review, Card insight page, AI notes, text or CSV paste, Moxfield and any other site, SSE, deck versions compare, nightly backups, "Edit tags".

**Simplifications made for MVP1**, so each Haiku agent has less to coordinate:

1. **No `ops.jobs` queue and no SSE.** Every call in MVP1 is fast enough to be synchronous: Archidekt fetch (one request), resolve (one query), analysis (under 1 s). After a successful ingest, `ingest` calls `analysis POST /tags/rebuild` over HTTP. The jobs table and SSE come back with the LLM worker in MVP2.
2. **Import is one synchronous request.** `POST /api/v1/imports {url}` fetches, resolves and either returns `done` with a `deck_id`, or `needs_input` (no commander found, or cards not found). `POST /imports/{id}/answers` finishes it.
3. **Archidekt gives us ids directly.** In the real response, `cards[].card.uid` is the Scryfall printing id and `cards[].card.oracleCard.uid` is the Scryfall oracle_id (checked against the local database: Korvold's ids match). So resolution is mostly by `scryfall_id`, with name lookup as the fallback.
4. **Placeholder keyword rules.** The fixed keyword list is still being defined elsewhere. MVP1 ships the 12 keywords and 12 relations used in the v3 Synergy mockup (`rules/keywords.yaml`, written in step 0). Swapping the file later needs no code change.
5. **Migrations are plain SQL files** run by one tool (`goose`) for all schemas, instead of goose plus Alembic. One tool, one folder, easier for every agent to read.
6. **One deck version per import.** Re-import creates a new version (the table exists), but there's no compare UI.

---

## 3. How the agents run

- **Model:** every build agent is a Claude Code subagent on **Claude Haiku** (`model: "haiku"` in the Agent tool, which is Claude Haiku 5.5, `claude-haiku-5-5`).
- **Orchestrator:** the main Claude Code session in this folder writes step 0 (contracts), launches the agents, reviews their reports, merges, and runs integration. See open question Q1.
- **Isolation:** each agent runs with `isolation: "worktree"` on its own branch `mvp1/<agent-id>`. Agents own disjoint paths, so merges are conflict-free by design.
- **Rules every brief includes** (the "standing rules" block, pasted verbatim at the top of each brief):

```
STANDING RULES
1. Write ONLY inside the paths listed under "You own". Read anything.
2. Never edit contracts/, migrations/, rules/, go.mod, go.sum, docker-compose.yml,
   or another agent's paths. If you think a contract is wrong, STOP and report it;
   do not work around it.
3. Do not add dependencies beyond the ones listed in your brief. If you need one, STOP and report.
4. Run every acceptance command in your brief. Paste their final output in your report.
5. If an acceptance test still fails after two fix attempts, STOP and report what fails and why.
6. No network calls in tests. Use the fixtures named in your brief.
7. Commit on your branch with message "mvp1(<agent-id>): <summary>". Do not push. Do not merge.
8. Final report, in this order: DONE or BLOCKED; files created; acceptance output;
   anything you were unsure about.
```

- **Escalation rule (Donovan's):** if an agent is BLOCKED twice on the same task, the orchestrator splits the task smaller or fixes the contract. It may only re-run the task on a larger model (Sonnet) **after asking Donovan**.

---

## 4. Repository layout (created in step 0)

```
MTG-Deck-Visualiser/
  .gitattributes .gitignore .env.example docker-compose.yml Makefile README.md
  contracts/
    api.yaml            # public REST API for web (OpenAPI 3.1), with examples
    carddb.yaml         # internal
    importer.yaml       # internal
    analysis.yaml       # internal
    schemas/            # JSON Schemas shared across languages
      card-ref.json  normalised-deck.json  deck-analysis.json  bracket.json  power.json
  migrations/           # goose SQL, one numbered file per schema
    00001_roles_schemas.sql 00002_card.sql 00003_ingest.sql 00004_importer.sql
    00005_app.sql 00006_analysis.sql
  rules/
    keywords.yaml       # 12 placeholder keywords, roles, regexes, oracle-tag map, relations
    power-weights.yaml  # six sub-score weights and bracket bands
  fixtures/
    cards-mini.sql      # ~60 real cards (the Korvold sample deck + edge cases) for carddb/analysis tests
    archidekt/          # saved Archidekt responses: public deck, no-commander deck, 404 body
    spellbook/          # 5 variants incl. one two-card infinite combo in the Korvold list
  go/
    go.mod go.sum       # ONE module, all deps pre-added in step 0
    internal/gen/       # oapi-codegen output (servers + clients), generated in step 0
    internal/platform/  # step 0: config, slog, pgx pool, health handler, request id
    cmd/carddb/ internal/carddb/        # agent B
    cmd/importer/ internal/importer/    # agent C
    cmd/api/ internal/api/              # agent G
  py/
    common/mtg_common/  # step 0: db connect, settings, generated pydantic models
    ingest/             # agent A
    analysis/           # agents D, E, F (split by file, see below)
  web/                  # step 0 scaffold; agents H, I, J own route folders
  docs/
```

---

## 5. Step 0: shared foundations (orchestrator, sequential, before any agent)

Done in the main session because every later brief depends on it. Nothing here is a judgment call for an agent.

1. `git init`, `.gitignore` (`.env`, `data/`, `node_modules/`, `.next/`, `__pycache__/`, `*.sqlite`), `.gitattributes`, first commit of the existing `pipeline/` and `docs/`.
2. `docker-compose.yml`:
   - `db`: `postgres:16`, volume `pgdata`, port `127.0.0.1:5432`, health check `pg_isready`.
   - `migrate`: one-shot goose container running `migrations/` then exiting; every service `depends_on: migrate (service_completed_successfully)`.
   - `ingest` (8001), `carddb` (8002), `importer` (8003), `analysis` (8004), `api` (8000 → `127.0.0.1:8000`), `web` (3000 → `127.0.0.1:3000`). Internal ports are not published.
   - Volumes `pgdata`, `bulk-cache`.
   - Per-service DB roles from `.env`: `ingest_rw` (card, ingest), `carddb_ro` (read card), `importer_rw` (importer), `analysis_rw` (analysis, read card), `api_rw` (app, read analysis).
3. Migrations, matching the Data model table in the backend plan, MVP1 subset:
   - `card`: `cards` (adds `game_changer boolean not null default false`, `legal_commander boolean`, `faces jsonb`, `image_uris jsonb`), `printings`, `card_names (name, oracle_id, is_exact)`, `oracle_tags`, `card_oracle_tags`, `rulings`, `combos (id text pk, bracket_tag text, card_count int, mana_needed text, results jsonb, raw jsonb)`, `combo_cards (combo_id, oracle_id)`, `data_versions`. Plus `pg_trgm` extension and a trigram index on `card_names.name`.
   - `ingest.ingest_runs`, `importer.fetch_cache`.
   - `app`: `decks`, `deck_versions`, `deck_cards`, `deck_intent`, `imports`, `settings` (seeded with `extra_turn_threshold = 2`).
   - `analysis`: `mechanic_rules`, `card_mechanics`, `deck_analysis`.
4. Contracts. Every response shape the UI needs is in `contracts/api.yaml` **with a full example taken from the mockups' Korvold data**, so the web agents can build against a mock server:
   - `GET /api/v1/decks`, `GET/PATCH/DELETE /api/v1/decks/{id}`
   - `GET /api/v1/import/sources` (MVP1: Archidekt supported; others listed as "coming later")
   - `POST /api/v1/imports`, `GET /api/v1/imports/{id}`, `POST /api/v1/imports/{id}/answers`, `POST /api/v1/decks/{id}/reimport`
   - `GET /api/v1/decks/{id}/bracket`, `GET /api/v1/decks/{id}/power`, `PUT /api/v1/decks/{id}/intent`
   - `GET /api/v1/decks/{id}/synergy/graph?focus=&depth=1`, `/synergy/keywords`, `/synergy/themes`
   - `GET /api/v1/system/status`, `POST /api/v1/system/ingest`, `GET/PUT /api/v1/settings`
   - Error shape for all services: `{error: {code, message, service?}}`; 503 names the failing service.
   - `carddb.yaml`, `importer.yaml`, `analysis.yaml`: the internal endpoints from the backend plan, MVP1 subset.
   - `schemas/deck-analysis.json` defines the single JSON document `analysis` stores per deck version: `stats`, `tags`, `synergy`, `keyword_map`, `themes`, `health`, `bracket`, `power`, `rules_version`, `data_version`.
5. `rules/keywords.yaml`: the 12 keywords from the v3 Synergy mockup with id, name, two-letter badge, colour, definition, role patterns (`enabler` regexes, `payoff` regexes over lower-cased Oracle text), Scryfall Oracle Tag slugs that map to it, and the 12 relations (`Sac outlet → Dies trigger`, etc.). `rules/power-weights.yaml`: the six sub-scores and weights, and bands per bracket (B1 1–3, B2 3–5, B3 5–7, B4 7–9, B5 9–10).
6. Fixtures: `fixtures/cards-mini.sql` generated from the current `data/cards.sqlite` for the sample deck's cards plus edge cases (Fire // Ice, Start // Fire, Delver of Secrets, Sol Ring, Lightning Bolt, one Game Changer, one extra-turn card, one mass land denial card). Archidekt and Spellbook fixtures from the saved samples, plus a hand-edited copy with the Commander category removed.
7. Codegen, run once and committed: `oapi-codegen` (Go servers and clients into `go/internal/gen`), `datamodel-code-generator` (Pydantic models from `contracts/schemas` into `py/common`), `openapi-typescript` (types into `web/src/api/schema.d.ts`). A `make gen` target re-runs it.
8. Skeletons that compile and pass `/health`: each Go `cmd/*/main.go`, each FastAPI `app.py`, one multi-stage Dockerfile for Go (`golang:1.26` → distroless) and one for Python (`python:3.12-slim` + `uv`).
9. Web scaffold: `create-next-app` (TypeScript, App Router, ESLint, `src/`), Node 24 base image, the dark theme tokens and fonts from the mockups (`#111318` background, `#F0A04B` accent, Space Grotesk, IBM Plex Sans, IBM Plex Mono) in `web/src/styles/tokens.css`, the top nav (`web/src/components/AppHeader.tsx`), a typed fetch client in `web/src/api/client.ts`, Next.js rewrites `/api/* → http://api:8000/api/*`, and a `pnpm mock` script that serves `contracts/api.yaml` examples with Prism on port 8000.
10. Check: `docker compose up -d --build` brings all services up healthy, `make gen` is a no-op, and the commit is tagged `mvp1-contracts`.

**Gate:** no agent starts until step 0 is committed and tagged. Agents branch from `mvp1-contracts`.

---

## 6. Agent briefs

Ten Haiku agents in three waves. Every brief below is given to its agent **as written, after the standing rules block**. Each names exactly what to read, what to write and how it is checked.

### Wave 1 (start together right after step 0)

#### A · `ingest` (Python)

- **Goal:** port `pipeline/scryfall_ingest.py` to a Postgres service, add Game Changers and Commander Spellbook combos.
- **Read first:** `pipeline/scryfall_ingest.py`, `migrations/00002_card.sql`, `migrations/00003_ingest.sql`, `docs/reference/samples/spellbook-variant.json`, backend plan section 1.
- **You own:** `py/ingest/**`.
- **Deps allowed:** `httpx`, `ijson`, `psycopg[binary]` 3, `apscheduler` 3, `fastapi`, `uvicorn`, `pytest`.
- **Do:**
  1. Keep the download logic and rules from the script: User-Agent `MTGDeckVisualiser/0.1`, one call to `api.scryfall.com/bulk-data`, files from `data.scryfall.io`, skip when `updated_at` is unchanged, 30 s wait on 429.
  2. Load into staging tables (`card.<table>_staging`, created with `LIKE ... INCLUDING ALL` at run start) with `COPY`, then swap inside one transaction (truncate live, insert from staging). Port every rule in `load_oracle_cards` exactly: `NON_DECK_LAYOUTS`, `card_name()`, `card_oracle_id()`, the exact/face name rows.
  3. New columns: `game_changer` from the card's `game_changer` boolean; `legal_commander` = `legalities.commander == "legal"`.
  4. Spellbook: download `https://json.commanderspellbook.com/variants.json` (about 800 MB) to the `bulk-cache` volume, stream it with `ijson` (items under `variants.item`), and load `combos` (id, `bracketTag`, card count = number of `uses`, `manaNeeded`, `produces[].feature.name` as `results`) and `combo_cards` (`uses[].card.oracleId`). Skip variants whose `status` is not `OK`.
  5. Validation before swap: cards > 25,000; no null oracle_id; game changers between 30 and 150; combos > 1,000. Fail the run otherwise and leave live data untouched.
  6. CLI `python -m ingest run [--source scryfall|tags|spellbook|all] [--force]`, `python -m ingest verify` (port every check in `verify()`, plus "Game Changers flagged" and "combos loaded").
  7. HTTP: `POST /runs`, `GET /runs/latest`, `GET /health`. After a successful swap, call `POST http://analysis:8004/tags/rebuild` (log and ignore a failure).
  8. APScheduler: Mondays 04:00 local (`TZ` env), plus a catch-up run on start-up if the last success is older than 7 days.
- **Acceptance:**
  - `docker compose run --rm ingest pytest -q` passes: unit tests for name rules (the 8 cases in `verify()`), staging-swap rollback on failed validation (use a tiny JSONL fixture), and Spellbook parsing of `fixtures/spellbook/`.
  - Live (run by the orchestrator, needs internet): `docker compose run --rm ingest python -m ingest run --source all` then `python -m ingest verify` prints `ALL CHECKS PASSED`, about 34.6k cards and the current Game Changer count.

#### B · `carddb` (Go)

- **Goal:** the read API over `card` described in backend plan section 2, MVP1 subset.
- **Read first:** `contracts/carddb.yaml`, `migrations/00002_card.sql`, `go/internal/gen/carddb/`, `go/internal/platform/`, `fixtures/cards-mini.sql`.
- **You own:** `go/cmd/carddb/**`, `go/internal/carddb/**`.
- **Deps allowed:** what's in `go.mod` (pgx v5, the generated code). Plain SQL in Go; no sqlc in MVP1.
- **Do:** implement `GET /cards/{oracle_id}`, `POST /cards/batch`, `POST /resolve`, `GET /cards/search`, `GET /printings/{scryfall_id}`, `POST /combos/match`, `GET /meta/versions`, `GET /health`, against the generated server interface.
  - `/resolve` order per ref: `scryfall_id` → (`set`, `collector_number`) → exact name (`is_exact`) → face name. One exact hit = `resolved`; several = `ambiguous` with candidates; none = `not_found`. Names compare case-insensitively.
  - `/combos/match`: return combos where **every** `combo_cards.oracle_id` is in the input set.
- **Acceptance:** `cd go && go test ./internal/carddb/...` passes using a test database loaded from `fixtures/cards-mini.sql` (tests start Postgres with `docker compose up -d db` and use `TEST_DATABASE_URL`). Required cases: Sol Ring by name; `fire` → ambiguous with exactly Fire // Ice and Start // Fire; `insectile aberration` → Delver; Sol Ring by `c21`/`263`; a fixture two-card combo matched only when both cards are present; `/cards/batch` with 100 ids under 50 ms.

#### C · `importer` (Go)

- **Goal:** turn an Archidekt deck URL into a `NormalisedDeck` (`contracts/schemas/normalised-deck.json`).
- **Read first:** `contracts/importer.yaml`, `contracts/schemas/normalised-deck.json`, `contracts/schemas/card-ref.json`, `docs/reference/samples/archidekt-deck-29094880.json`, `fixtures/archidekt/`.
- **You own:** `go/cmd/importer/**`, `go/internal/importer/**`.
- **Do:**
  1. URL router: accept `archidekt.com/decks/{id}` and `archidekt.com/decks/{id}/{slug}` (with or without `www.`, `http(s)`, trailing slash or query). Any other host returns `422` with `{error:{code:"unsupported_site", message}}`, naming the site when it's Moxfield, EDHREC, TappedOut or Deckstats.
  2. Fetch `https://archidekt.com/api/decks/{id}/` once, 10 s timeout, User-Agent `MTGDeckVisualiser/0.1`, no retries. 404 or `private: true` → `{error:{code:"deck_not_public"}}`.
  3. Map: deck `name`; skip cards with non-null `deletedAt`; each card becomes `CardRef {qty: quantity, name: card.oracleCard.name, scryfall_id: card.uid, oracle_id: card.oracleCard.uid, set: card.edition.editioncode, collector_number: card.collectorNumber, site_tags: categories}`. Board: `commander` if any of its categories is `Commander` (case-insensitive); `maybe` if every one of its categories has `includedInDeck: false` in the deck's top-level `categories`; else `main`. Also return `edh_bracket` (the deck's `edhBracket`, may be null) for pre-filling the target.
  4. Store each fetch in `importer.fetch_cache` (url, fetched_at, http_status, body), kept 30 days.
  5. Endpoints: `POST /fetch {url}`, `GET /sources`, `GET /health`.
- **Acceptance:** `cd go && go test ./internal/importer/...` passes with an `httptest` server replaying the fixtures (no internet): the sample deck gives 1 commander (Korvold) and 100 total quantity across commander + main; the no-commander fixture gives 0 commanders; URL table test with 10 valid and 6 invalid URLs; 404 and private fixtures give `deck_not_public`; a slow server gives a timeout error in about 10 s (use a shortened timeout in tests).

#### D · `analysis` tagging (Python)

- **Goal:** baseline mechanic tags for every card from `rules/keywords.yaml`.
- **Read first:** `rules/keywords.yaml`, `migrations/00006_analysis.sql`, `contracts/analysis.yaml`, `py/common/`, `fixtures/cards-mini.sql`.
- **You own:** `py/analysis/analysis/tagging.py`, `py/analysis/analysis/rules.py`, `py/analysis/tests/test_tagging.py`.
- **Do:** `rules.load(path) -> Rules` (validates the YAML, computes `rules_version` as the file's SHA-256 prefix). `tagging.rebuild(conn, rules)` runs each keyword's regexes over every card's lower-cased Oracle text and maps Oracle Tags through `oracle_tag_map`, writing `analysis.card_mechanics (oracle_id, keyword, role, source)`. `tagging.tags_for(conn, oracle_ids) -> dict[oracle_id, list[Tag]]`. Must finish for 34.6k cards in under 30 s (use one `SELECT` and `COPY`).
- **Acceptance:** `docker compose run --rm analysis pytest -q tests/test_tagging.py` passes with a golden table of 20 cards from `cards-mini.sql` and their expected keyword/role pairs (Viscera Seer → Sac outlet/enabler; Blood Artist → Dies trigger/payoff; Sol Ring → Ramp; and so on). The golden table is written by you from the rules file; flag any card where the placeholder regex is clearly wrong in your report instead of bending the rule.

#### E · `analysis` deck engine (Python)

- **Goal:** everything per deck except bracket and power: stats, synergy edges, focus graph, keyword map, themes, health checks.
- **Read first:** `contracts/schemas/deck-analysis.json`, `contracts/analysis.yaml`, `rules/keywords.yaml`, `docs/reference/mockups/V3Synergy.dc.html` (the `DATA`, `REL`, `HC`, `AB`, `DEF` arrays show the intended maths), `docs/reference/mockups/V4Deck.dc.html`.
- **You own:** `py/analysis/analysis/deck.py`, `py/analysis/analysis/synergy.py`, `py/analysis/analysis/themes.py`, `py/analysis/tests/test_deck.py`, `py/analysis/tests/test_synergy.py`.
- **Input contract:** pure functions. Input is a list of `DeckCard {oracle_id, name, qty, board, type_line, cmc, mana_cost, color_identity, tags: [Tag]}`; no database access in these files.
- **Do:**
  - `deck.stats(cards)`: total, lands, spells, mana curve (0–7+), average mana value of non-lands, colour pip counts.
  - `synergy.edges(cards, rules)`: for each rule relation `A → B`, an edge from every card with keyword A as enabler to every other card with keyword B as payoff (and the reverse role pairs the rules file lists). Each edge records the rule. Per-card link count and score = links ÷ most-linked card × 100, rounded.
  - `synergy.focus(cards, edges, focus_id, depth=1)`: nodes and edges within depth, grouped by keyword.
  - `synergy.keyword_map(cards, edges, rules)`: each keyword with card count, enabler count, payoff count, cards, and pair weights between keywords; keywords with cards but no rule are listed as "not in a rule yet".
  - `themes.themes(cards, edges, rules)`: one theme per engine keyword with at least 3 cards; core cards (only that theme), bridge cards (two or more themes), strength, and a gap list (keywords whose relation partner has fewer than 3 cards). Use `networkx` only if needed.
  - `deck.health(cards, stats)`: card count is 100, lands between 33 and 40, every card's colour identity fits the commander's, at least 8 ramp, 8 draw, 5 removal (by keyword tags), with pass/warn and a one-line message each.
- **Acceptance:** `docker compose run --rm analysis pytest -q tests/test_deck.py tests/test_synergy.py` passes on a fixture built from the V3 mockup's `DATA` array (66 spells with their tags): Korvold's link count is the highest; Sol Ring has 0 links; the keyword map has the 12 relations; themes include Sac outlet and Dies trigger with Korvold as a bridge card; health flags a 99-card deck.

#### F · `analysis` bracket and power (Python)

- **Goal:** bracket estimate with reasons, and the power score.
- **Read first:** `contracts/schemas/bracket.json`, `contracts/schemas/power.json`, `rules/power-weights.yaml`, `docs/reference/mockups/V4Deck.dc.html` (Bracket check panel and Power panel), backend plan section 4b.
- **You own:** `py/analysis/analysis/bracket.py`, `py/analysis/analysis/power.py`, `py/analysis/tests/test_bracket.py`, `py/analysis/tests/test_power.py`.
- **Do:**
  - `bracket.estimate(cards, combos, intent, settings)`: rules, each producing `{name, value, status, detail, cards[]}` and a floor:
    - Game Changers: 0 → no floor; 1–3 → floor 3; 4+ → floor 4.
    - Mass land denial (keyword tag or a fixed list in the rules file) → floor 4.
    - Extra-turn cards: count ≥ `settings.extra_turn_threshold` (default 2) → floor 4; 1 → floor 3.
    - Two-card combos: any matched combo with `card_count == 2` → floor 4.
    - Commander legality: any card not `legal_commander` → reason "not legal", status fail.
    - Estimate = highest floor, minimum 2 (minimum 1 only if every rule is clear and intent says casual), capped at 4. Intent can raise to 5 only when `is_cedh` is true. Intent never lowers a floor.
    - Compare with the user's target: `{target, over_by, cards_to_cut[]}`.
  - `power.score(cards, stats, bracket, weights)`: six sub-scores 0–10 (speed: avg mana value and ramp count; consistency: tutors and draw; interaction: removal and wipes; win power: combos and payoff density; mana base: land count and colour fit; resilience: recursion), weighted average, clamped to the bracket's band, each with its top driver cards. Label `source: "rules"`.
- **Acceptance:** `docker compose run --rm analysis pytest -q tests/test_bracket.py tests/test_power.py` passes: 0 GCs and no combos → B2; 2 GCs → B3; 4 GCs → B4 with all 4 listed; a two-card combo → B4; one extra turn with threshold 2 → B3, two → B4; target 3 with 4 GCs → `over_by: 1`; cEDH intent lifts B4 to B5; power stays inside the band in every case; weights change the result when edited.

### Wave 2 (start when the named Wave 1 agents report DONE)

#### G · `api` (Go). Needs: step 0 only (it tests against stubs), but its integration test runs after B, C and the analysis service (D+E+F, merged)

- **Goal:** the public API in `contracts/api.yaml`, MVP1 subset, orchestrating the internal services.
- **Read first:** `contracts/api.yaml`, the three internal contracts, `migrations/00005_app.sql`, `go/internal/gen/`, backend plan section 3 and the "Import, end to end" steps (minus 6–8).
- **You own:** `go/cmd/api/**`, `go/internal/api/**`.
- **Do:**
  - Import flow: `POST /imports {url}` → insert `app.imports` (`fetching`) → `importer /fetch` → `carddb /resolve` (by scryfall_id, then name) → if no commander or any `not_found`/`ambiguous` → `needs_input` with `pending_choices` → else save deck, version, cards → `analysis /analyse {deck_version_id}` → `done` with `deck_id`. `POST /imports/{id}/answers` applies picks and finishes the same way. `decklist_hash` = SHA-256 of sorted `oracle_id:qty` for commander + main. Re-import with the same hash creates no new version.
  - Decks list and detail, bracket, power, intent (PUT re-runs analysis), the three synergy reads (read from `analysis.deck_analysis` through `analysis` HTTP), system status and ingest trigger (proxy to `ingest`), settings.
  - Errors: a down service gives 503 `{error:{code:"service_unavailable", service}}`; validation errors give 422.
  - Bind `0.0.0.0:8000` in the container; Compose publishes it on `127.0.0.1` only.
- **Acceptance:** `cd go && go test ./internal/api/...` passes with `httptest` stubs for importer, carddb and analysis: happy import; no-commander import → `needs_input` → answers → `done`; unknown card → `needs_input`; importer down → 503 naming `importer`; same deck twice → one version; every handler's response validates against `contracts/api.yaml` (use `kin-openapi`'s response validator in tests, pre-added in step 0).

#### Analysis service wrapper (part of wave 2, given to agent D again after D, E, F are DONE)

- **Goal:** wire D, E, F into the FastAPI app.
- **You own:** `py/analysis/analysis/app.py`, `py/analysis/analysis/service.py`, `py/analysis/tests/test_app.py`.
- **Do:** `POST /analyse {deck_version_id}` loads the deck from `app.deck_cards` (read-only grant) + `card.cards` + tags, runs stats, synergy, themes, health, bracket (with combos from `card.combos` via `combo_cards`), power, and stores one `analysis.deck_analysis` row with `rules_version` and `data_version`. `GET /analysis/{deck_version_id}` with `focus` and `depth` query params for the graph. `GET /cards/{oracle_id}/tags`. `POST /tags/rebuild`.
- **Acceptance:** `docker compose run --rm analysis pytest -q` (all analysis tests) passes, including an app test that loads `cards-mini.sql`, inserts the Korvold sample as a deck version, calls `/analyse`, and validates the stored JSON against `contracts/schemas/deck-analysis.json` in under 1 s.

#### H · web: My decks + Import (Next.js)

- **Read first:** `docs/reference/mockups/V4Home.dc.html`, `docs/reference/mockups/V4Import.dc.html`, `contracts/api.yaml`, `web/src/api/`, `web/src/styles/tokens.css`, `web/src/components/AppHeader.tsx`.
- **You own:** `web/src/app/page.tsx` (My decks), `web/src/app/import/**`, `web/src/components/home/**`, `web/src/components/import/**`, `web/tests/home.spec.ts`, `web/tests/import.spec.ts`.
- **Do:** rebuild the mockups as React server and client components with the same colours, fonts, spacing and copy, using the typed client. My decks: table with name, commander, colour pips, bracket chip with "aim" note, power, source; empty state with the Import button. Import: link box, supported-sites list (MVP1 shows Archidekt as supported and every other site as "coming later"; no paste box), fetching state, error states for `unsupported_site` and `deck_not_public`, the found-deck panel, the optional target bracket picker (pre-filled from `edh_bracket` when present) and intent questions, the `needs_input` commander picker, and "Visualise deck →" going to `/decks/{id}`. Keyboard focus rings and reduced-motion rules as in the mockup.
- **Acceptance:** `cd web && pnpm lint && pnpm build` pass; `pnpm test:e2e tests/home.spec.ts tests/import.spec.ts` (Playwright against `pnpm mock`) passes: decks list renders 3 rows from the example; pasting an Archidekt link reaches the found-deck panel; a Moxfield link shows the "coming later" message; the commander picker appears for the `needs_input` example.

#### I · web: Deck overview

- **Read first:** `docs/reference/mockups/V4Deck.dc.html`, `contracts/api.yaml`, the shared web files listed for H.
- **You own:** `web/src/app/decks/[id]/page.tsx`, `web/src/components/deck/**`, `web/tests/deck.spec.ts`.
- **Do:** header; summary tiles (Cards, Mana curve, Colour pips, Deck synergy, Bracket, Power); "Show" and "Group by" controls; card stacks grouped by type or role with GC / Combo / MLD / XT badges; the Bracket check panel (rules with status and cards, target picker that calls `PUT /intent`, "What the list can't show"); the Power panel with six weighted scores and the "calculated by fixed rules, not by AI" line; the selected-card side panel **without** the AI note and "Edit tags". Card images from the printing's `image_uris.normal`.
- **Acceptance:** `pnpm lint && pnpm build` pass; `pnpm test:e2e tests/deck.spec.ts` passes against the mock: tiles show 100/100, bracket B4 and power 7.0; changing the target to 2 sends a PUT with `target_bracket: 2`; clicking a GC card opens its panel with the bracket impact.

#### J · web: Synergy workspace

- **Read first:** `docs/reference/mockups/V3Synergy.dc.html`, `contracts/api.yaml` (the three `/synergy/*` examples), the shared web files listed for H.
- **You own:** `web/src/app/decks/[id]/synergy/**`, `web/src/components/synergy/**`, `web/tests/synergy.spec.ts`.
- **Deps allowed:** `d3-force` (pre-added in step 0). No other chart library.
- **Do:** one workspace with three tabs (Keyword map, Themes, Focus) sharing a context bar holding the selected keyword and card, exactly as the v3 mockup: keyword circles sized by card count, relation lines with pair numbers, pair comparison; themes hub layout with core and bridge cards; focus graph with depth 1, "Linked through" groups and the zero-link empty state. Two-letter badges so meaning never depends on colour alone.
- **Acceptance:** `pnpm lint && pnpm build` pass; `pnpm test:e2e tests/synergy.spec.ts` passes against the mock: picking "Sac outlet" on the map then switching to Themes keeps it selected; selecting a card and pressing its chip opens Focus centred on it; a zero-link card shows the empty state.

---

## 7. Order, dependencies and integration

```
Step 0 (orchestrator) ── tag mvp1-contracts
   │
   ├─ Wave 1, in parallel:  A ingest · B carddb · C importer · D tagging · E deck engine · F bracket+power
   │                        H web home+import · I web deck · J web synergy   (web runs on the mock API)
   │
   ├─ Wave 2:  G api (can start with Wave 1; only its stubs are needed)
   │           D-again: analysis service wrapper (after D, E, F merge)
   │
   └─ Integration (orchestrator)
```

Up to 9 agents can run at once in Wave 1. If that is too much load for the PC or the rate limit, run them in two batches: first A, B, C, D, E, F; then G, H, I, J.

**Merging.** After each agent reports DONE, the orchestrator reviews the diff (paths stay inside "You own"; acceptance output is real), merges `mvp1/<id>` into `main` with `--no-ff`, and re-runs that agent's acceptance on `main`.

**Integration steps (orchestrator, after all merges):**

1. `make gen` is a no-op (nobody changed contracts).
2. `docker compose up -d --build`; every `/health` is green.
3. Live ingest: `docker compose run --rm ingest python -m ingest run --source all`, then `verify` passes and `analysis` has rebuilt tags (check `analysis.card_mechanics` row count).
4. Point `web` at the real `api` (turn off the mock), open `http://localhost:3000`.
5. End-to-end checks (`web/tests/e2e-live.spec.ts`, written by the orchestrator):
   - Import `https://archidekt.com/decks/29094880` → done → Deck overview shows 100 cards, a bracket with reasons, a power score.
   - An Archidekt deck with no Commander category → commander picker → done.
   - A Moxfield link → "coming later" message, no crash.
   - Synergy workspace loads all three tabs for the imported deck.
   - Stop `carddb` → importing shows a clear "card database is unavailable" error, and My decks still loads.
   - Re-import the same link → no new version.
6. Donovan imports one of his own Archidekt decks and checks the bracket reasons by eye.

**MVP1 is done when** step 5 passes on Donovan's PC and he has seen his own deck in all four pages.

---

## 8. Model use

All ten build agents use Claude Haiku. The places where Haiku is most likely to struggle, and what the plan does about each before considering a bigger model:

| Risk | Mitigation in this plan | If it still fails |
| --- | --- | --- |
| Contracts and migrations (cross-cutting design) | Done in step 0 by the main session, not by a Haiku agent | n/a |
| E: synergy and themes maths | Pure functions, the mockup's data as a golden fixture, explicit formulas | Split themes into its own agent; then ask Donovan about Sonnet |
| J: interactive Synergy workspace | One page, one chart library, the mockup's own JS as reference | Split Keyword map, Themes and Focus into three agents; then ask Donovan about Sonnet |
| G: import orchestration | Every downstream service stubbed, every path an explicit test | Split import from the read endpoints; then ask Donovan |

No agent will be moved to Sonnet without Donovan's yes.

---

## 9. Open questions for Donovan

1. **Who runs step 0 and integration?** The plan has the main Claude Code session do the contracts, merges and final checks, because they're design-heavy and every agent depends on them. That session runs on whatever model Claude Code is set to. Is that fine, or should step 0 also be split into Haiku agents (slower, more review needed)?
2. **Install Node 24 on the PC?** Only needed to run the web dev server outside Docker. Everything works in Docker without it.
3. **Parallelism.** Run all of Wave 1 at once (9 agents), or in two batches?

---

## 10. As built (2026-12-10)

All agents ran on Claude Haiku; no larger model was used. Changes from the plan above, made during the build:

- Contracts are OpenAPI only (`contracts/common.yaml` holds the shared schemas); there is no separate `contracts/schemas/` folder. The public API returns the whole analysis with `GET /decks/{id}` instead of separate `/bracket`, `/power` and `/synergy/*` reads; only `/synergy/focus` is its own call.
- Import has a `ready` state (preview, then the owner confirms with an optional target bracket and intent) before the deck is saved.
- Analysis gets the deck's cards from `api` in the request, so it never reads the `app` schema.
- Python packages live at `py/<service>/` (for example `py/analysis/synergy.py`); `py/analysis/types.py` and `rules.py` were written in step 0.
- The web app pins Node 24 per project (`devEngines` in `web/package.json`); the PC's global Node 20 is untouched.
- Test data: `scripts/make_fixtures.py` (from the local SQLite cards), `scripts/test-db.sh <name>` (one test database per agent), `scripts/make-mock-data.sh` (web mock data from a real analysis).

Checks on main: Go tests (carddb, importer, api), 117 analysis tests, 7 ingest tests, 20 web Playwright specs on the mock API, and 4 live end-to-end specs on the real stack (`pnpm exec playwright test -c playwright.live.config.ts`). First live ingest: 35,129 cards, 53 Game Changers, 131,811 combos in 1m44s.

## 11. MVP2 as built (2026-12-10)

- **AI** runs in a new Python service `llm` (port 8005) through any OpenAI-compatible chat completions API. Every provider
  setting is required in `.env`, with no defaults: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_CARD_MODEL`, `LLM_ESCALATION_MODEL`,
  `LLM_SUMMARY_MODEL`, `LLM_DEEP_MODEL`. If any is missing, the AI is off and the app names the missing variables.
  There is no spending cap and no pricing (Donovan's decision); token counts per call are logged in `llm.usage`.
  `rules/llm.yaml` only holds the batch size and prompt versions.
- **Flow:** new deck version → api queues the card pass → llm checks only uncached cards (cache key: oracle_id + Oracle text hash +
  prompt version) → llm calls `POST /api/v1/internal/ai-ready` → api re-runs analysis (effective tags = baseline − AI removals + AI
  additions with reasons) and queues the summary review (cached by decklist hash).
- **UI:** Deck page AI status bar, AI summary panel with an optional deep review, AI tags with reasons in the card panel, and a
  read-only Card insight page at `/decks/{id}/cards/{oracle_id}`. Nothing asks the user to check the AI.
- **Keyword list:** `rules/keywords.draft.yaml` (57 keywords, 70 pairs) waits for review; rules can now also match card types.
- **Tests:** `scripts/fake_openai.py` is a fake OpenAI-compatible server for testing the AI flow end to end without a key.
