# Agent G · api (Go)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** the public REST API in `contracts/api.yaml`, which the web app calls. It owns the `app` schema and orchestrates
`importer`, `carddb`, `analysis` and `ingest` over HTTP.

**You own:** `go/cmd/api/**`, `go/internal/api/**`.

**Your test database:** `mtg_test_api` → from the host: `postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_api?sslmode=disable`.

**Read first**
- `contracts/api.yaml` (every description is a requirement), `contracts/common.yaml`
- The internal contracts you call: `contracts/importer.yaml`, `contracts/carddb.yaml`, `contracts/analysis.yaml`, `contracts/ingest.yaml`
- Generated Go: `go/internal/gen/publicapi` (your strict server interface, `HandlerWithOptions`), and the **clients**
  `go/internal/gen/{importerapi,carddbapi,analysisapi,ingestapi}` (`NewClientWithResponses`), `go/internal/gen/commonapi`
- `go/internal/platform/platform.go`
- `migrations/00004_app.sql` (your tables)

**Allowed packages:** standard library, pgx v5, `github.com/getkin/kin-openapi` (tests only), the generated packages, `mtgviz/internal/platform`.

## Structure

| File | Contents |
| --- | --- |
| `go/internal/api/server.go` | `Server` struct (pool + four clients), implements `publicapi.StrictServerInterface`; `NewHandler(...) http.Handler` mounting with `publicapi.HandlerWithOptions(publicapi.NewStrictHandler(s, nil), publicapi.StdHTTPServerOptions{BaseURL: "/api/v1", BaseRouter: mux})` plus `GET /health` |
| `go/internal/api/store.go` | all SQL on `app.*` (plain SQL with `$n` params; transactions for multi-row writes) |
| `go/internal/api/imports.go` | the import flow |
| `go/internal/api/decks.go` | decks, intent, reimport, focus |
| `go/internal/api/system.go` | sources, system status, ingest trigger, settings |
| `go/internal/api/errors.go` | helpers that turn downstream failures into the contract's errors |
| `go/cmd/api/main.go` | env: `DATABASE_URL`, `PORT` (8000), `CARDDB_URL`, `IMPORTER_URL`, `ANALYSIS_URL`, `INGEST_URL`; HTTP clients with a 30 s timeout (importer: 15 s) |

## Error rules
- A downstream service that can't be reached or answers 5xx → **503** `{"error":{"code":"service_unavailable","message":"The <name> service isn't responding. Check that Docker is running.","service":"<name>"}}`
  with name `importer`, `carddb`, `analysis` or `ingest`.
- Importer 422 → pass it through as **422** with the same `code`, `message` and `site`.
- Unknown deck or import id → 404 `not_found`. Bad input → 422 `validation_failed`. Anything else → 500 `internal` (log it).

## Import flow (`imports.go`)

**`POST /imports {url}`**
1. `importer POST /fetch {url}` → `NormalisedDeck`.
2. `carddb POST /resolve {refs: deck.cards}` (all boards, same order).
3. `carddb POST /cards/batch` for every resolved oracle_id (you need `type_line`, `oracle_text`, `color_identity`, `game_changer`, `image_uris`).
4. Work out:
   - **Commanders** = resolved refs with board `commander`.
   - **Unresolved** = commander + main refs whose status is `ambiguous` or `not_found` → `UnresolvedCard{index, name, qty, status, candidates}`.
     Unresolved **maybe** refs are dropped silently.
   - `needs_commander` = no commanders. Then `commander_candidates` = resolved commander/main cards whose `type_line` contains
     `Legendary Creature` or whose `oracle_text` contains `can be your commander`.
   - **Preview** (`ImportPreview`): `deck_name`; `commanders` (CardCandidate); `card_count` = sum of qty over commander + main refs;
     `line_count` = commander + main refs; `matched_count` = how many of those resolved; `maybe_count` = sum of qty of maybe refs;
     `color_identity` = union of the commanders' identities in WUBRG order; `off_color_count` = resolved commander/main cards whose
     identity is not inside it (0 when no commander); `game_changers` = resolved commander/main cards with `game_changer`;
     `two_card_combos` = number of `carddb POST /combos/match` results with `card_count == 2` for the resolved commander/main ids;
     `edh_bracket` from the deck.
   - `status` = `needs_input` if `needs_commander` or any unresolved, else `ready`.
5. Insert `app.imports` (url, status, normalised, resolved, pending_choices, preview) and return **201** with the `Import`.

**`POST /imports/{id}/answers`**
1. 404 if unknown; 409 `already_done` if status is `done`.
2. Apply answers to the stored normalised deck: each `picks[i]` sets the oracle_id of card `index` (null → drop the card);
   `commander_oracle_ids` moves those cards to board `commander` (each must be a resolved card of this deck, else 422).
3. If a commander is still missing or any commander/main card still has no oracle_id → update the import and return **200** with
   `status: needs_input` and the remaining choices.
4. Otherwise save, in **one transaction**:
   - Find an existing deck with the same `source_site` and `source_deck_id`. If found, reuse it; else insert `app.decks`
     (`name` = `answers.name` or the deck name; `commander_oracle_ids`; `color_identity`; `source_site`, `source_url`, `source_deck_id`).
   - `decklist_hash` = lower-case hex sha256 of the lines `"<oracle_id>:<qty>"` for commander + main cards (qty summed per
     oracle_id across those two boards), sorted, joined by `"\n"`.
   - If the reused deck's current version has the same hash, keep that version; else insert `app.deck_versions` and its
     `app.deck_cards` (merge duplicate `(oracle_id, board)` rows by summing qty; `name` = our card name; keep `scryfall_id`, `site_tags`),
     and set `decks.current_version_id`, `updated_at`.
   - Upsert `app.deck_intent` from `answers.intent` (all fields may be null).
   - Set the import to `done` with `deck_id`.
5. After the commit, call `analysis POST /analyse` (see "Analyse" below). If it fails, still return **200 done** (the deck page retries).

## Analyse (used by imports, intent and reimport)
`analysis POST /analyse {deck_version_id, cards: [{oracle_id, qty, board}], intent, settings: {extra_turn_threshold}}`, where
cards come from `app.deck_cards` of that version, intent from `app.deck_intent` (or all nulls) and the threshold from
`app.settings` (default 2).

## Decks (`decks.go`)
- `GET /decks`: every deck, most recent of `opened_at`/`updated_at` first. For each: commanders (oracle_id, name, image_uris via one
  `carddb POST /cards/batch` for all decks' commanders), `card_count` (sum of commander + main qty), and from
  `analysis GET /analysis/{current_version_id}`: `bracket` (estimate), `bracket_name`, `over_by`, `power` (score). If analysis is
  missing or down, those are null/0, and the list still returns 200. `target_bracket` from `app.deck_intent`.
  `pending_imports`: imports with status `needs_input` or `ready`, no deck_id, created in the last 30 days, newest first, with
  `deck_name` and `commander_names` from the stored preview, and `reason` = `"Pick a commander"` / `"Choose N cards"` / `"Ready to finish"`.
- `GET /decks/{id}`: `analysis GET /analysis/{version}`; on 404 run Analyse first, then return it. Set `opened_at = now()`.
  `stale` = the analysis's `data_version` differs from `carddb GET /meta/versions` `data_version` (false if carddb is down).
  Analysis down → 503 (service analysis).
- `PATCH /decks/{id}`: rename (1–200 chars) → `DeckSummary` (bracket fields from the stored analysis, like the list).
- `DELETE /decks/{id}` → 204 (cascade deletes versions and cards; imports keep their row with `deck_id` null).
- `PUT /decks/{id}/intent`: upsert `app.deck_intent`, run Analyse, return `DeckDetail`.
- `POST /decks/{id}/reimport`: fetch `source_url` again → resolve. If any commander/main card doesn't resolve or there's no
  commander → 422 `validation_failed` `"This deck changed in a way that needs your input. Import the link again."`. Else compute the
  hash: same → `{changed: false}` with the current version; different → new version + cards in one transaction, then Analyse,
  `{changed: true}`.
- `GET /decks/{id}/synergy/focus`: proxy to `analysis GET /analysis/{version}/focus` (404 passes through as 404).

## System (`system.go`)
- `GET /import/sources`: `importer GET /sources` plus a `note` per site: archidekt `"Public and unlisted decks"`, edhrec
  `"Can't import EDHREC pages; use the deck's Archidekt link"`, every other `"Coming later"`.
- `GET /system/status`: `carddb GET /meta/versions` (data_version + sources), `ingest GET /runs/latest` (null when 404 or down),
  and `services`: `GET /health` on carddb, importer, analysis, ingest with a 2 s timeout each → `{name, ok}`. Always 200.
- `POST /system/ingest`: `ingest POST /runs {source: "all"}` → 202 with `IngestRunSummary`; 409 passes through.
- `GET /settings` / `PUT /settings`: `extra_turn_threshold` in `app.settings` (1–10, else 422).

## Acceptance (you run these)

```
bash scripts/test-db.sh mtg_test_api
cd go && TEST_DATABASE_URL="postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_api?sslmode=disable" go test ./internal/api/... -count=1 -v
cd go && go vet ./... && go build ./...
```

Tests use `httptest.Server` stubs for importer, carddb, analysis and ingest (write small fake handlers that return
contract-shaped JSON; build the Archidekt-like deck in Go: a commander, 98 main cards with made-up ids, one GC) and the real
test DB for `app.*`. **Every** response your handler returns in the tests must be validated against `contracts/api.yaml` with
kin-openapi (`openapi3.NewLoader()` with `IsExternalRefsAllowed = true`, `LoadFromFile("../../../contracts/api.yaml")`,
`routers/gorillamux` or `routers/legacy`, `openapi3filter.ValidateResponse`). Required cases:
- happy import: POST /imports → 201 `ready` with a correct preview → answers with intent `{target_bracket: 3}` → 200 `done`
  with `deck_id`; the analysis stub received the right cards, intent and `extra_turn_threshold: 2`.
- no-commander import → `needs_input` with candidates → answers with `commander_oracle_ids` → `done`.
- an ambiguous card → `needs_input` → a pick → `done`; a pick with null drops the card.
- importer returns 422 unsupported_site → API returns 422 with `site`.
- importer stub closed (server shut down) → 503 with `service: "importer"`.
- importing the same deck twice → one deck, one version; importing it with one card changed → same deck, two versions.
- `GET /decks` lists the deck with bracket and power from the analysis stub; with the analysis stub down it still returns 200 with null bracket.
- `PUT /decks/{id}/intent` re-runs analysis; `DELETE` → 204 then `GET` → 404.
- `GET /system/status` returns 200 with one service down.
- settings round trip, and `extra_turn_threshold: 0` → 422.
