# Agent B · carddb (Go)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** implement the `carddb` read API over the `card` schema, exactly as `contracts/carddb.yaml` says.

**You own:** `go/cmd/carddb/**`, `go/internal/carddb/**`.

**Your test database:** `mtg_test_carddb` → from the host: `postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_carddb?sslmode=disable`.

**Read first**
- `contracts/carddb.yaml` and `contracts/common.yaml` (the API; every rule in their descriptions is a requirement)
- `go/internal/gen/carddbapi/gen.go` (generated: `StrictServerInterface`, request/response types, `NewStrictHandler`, `HandlerFromMux`)
- `go/internal/gen/commonapi/gen.go` (shared types such as `Card`, `CardRef`, `ResolvedRef`, `Combo`)
- `go/internal/platform/platform.go` (use `NewLogger`, `NewPool`, `Serve`, `Env`, `MustEnv`)
- `migrations/00002_card.sql` (the tables you read)
- `fixtures/cards-mini.sql` (the 212 real cards your tests run against)

**Allowed packages:** standard library, `github.com/jackc/pgx/v5` (+ `pgxpool`), the generated packages, `mtgviz/internal/platform`.
Plain SQL strings in Go. No ORM, no sqlc.

## Build

1. `go/internal/carddb/store.go`: a `Store` struct holding a `*pgxpool.Pool`, with one method per query.
   Use `$1`-style parameters only, never string-built SQL with values.
2. `go/internal/carddb/server.go`: a `Server` struct implementing `carddbapi.StrictServerInterface`.
3. `go/cmd/carddb/main.go`: read `DATABASE_URL` (required) and `PORT` (default 8002), open the pool, mount with
   `carddbapi.HandlerFromMux(carddbapi.NewStrictHandler(server, nil), mux)` on an `http.ServeMux`, serve with
   `platform.Serve`. Keep `GET /health` working.

## Endpoint rules

- `GET /cards/{oracle_id}`: one card with every field in `Card`, including `oracle_tags` (slugs from
  `card.card_oracle_tags` joined to `card.oracle_tags`, sorted) and `faces` (from the `faces` jsonb; for each face
  take `name`, `mana_cost`, `type_line`, `oracle_text`, `image_uris`). 404 with `{"error":{"code":"not_found",...}}` if unknown.
- `POST /cards/batch`: up to 500 ids in one query (`WHERE oracle_id = ANY($1)`), plus `missing`. Must answer a
  100-id request in under 50 ms on the local DB (no per-id queries).
- `POST /resolve`: the five-step order in the contract description, per ref:
  1. `scryfall_id` → `card.printings` → its `oracle_id` (`matched_by: scryfall_id`, also return `scryfall_id`)
  2. `oracle_id` present in `card.cards` (`matched_by: oracle_id`)
  3. `set` + `collector_number` → printing (compare set code lower-case) (`matched_by: set_number`)
  4. `lower(name)` in `card_names` with `is_exact` (`matched_by: exact_name`)
  5. `lower(name)` in `card_names` without `is_exact` (`matched_by: face_name`)
  - Steps 4 or 5 with more than one `oracle_id` → `status: ambiguous` with `candidates` (oracle_id, name, type_line, image_uris), sorted by name.
  - A step that finds an id which isn't in `card.cards` counts as not found for that step; continue to the next step.
  - Nothing → `not_found`, with up to 5 `candidates` from a trigram search: `ORDER BY similarity(name, $1) DESC` over
    `card.card_names` where `name % $1`.
  - Always return `name` (our full card name from `card.cards`) for resolved refs. Results keep the request order, with `index`.
  - Resolve all refs with a fixed small number of queries (batch each step with `ANY($1)`), not one query per ref.
- `GET /cards/search?q=&limit=`: trigram + prefix match on `card.card_names`, distinct oracle_ids, exact prefix matches first,
  then by `similarity` desc; return `CardCandidate`s.
- `GET /printings/{scryfall_id}`: the printing; 404 if unknown.
- `POST /combos/match`: combos where every `combo_cards.oracle_id` is in the input, sorted by `card_count` then `id`.
  SQL hint: `GROUP BY combo_id HAVING count(*) FILTER (WHERE oracle_id = ANY($1)) = count(*)`.
- `GET /meta/versions`: all `card.data_versions` rows sorted by source; `data_version` = first 12 hex chars of the
  sha256 of the lines `source=bulk_updated_at` joined by `\n` in source order (empty table → `"none"`).
- Unknown errors: 500 `{"error":{"code":"internal","message":"..."}}`, and log the error with `slog`.

## Acceptance (you run these)

```
bash scripts/test-db.sh mtg_test_carddb
cd go && TEST_DATABASE_URL="postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_carddb?sslmode=disable" go test ./internal/carddb/... -count=1 -v
cd go && go vet ./... && go build ./...
```

Tests (`go/internal/carddb/*_test.go`) call the real HTTP handler through `httptest` against the test DB, and must cover:
- `GET /cards/{id}` for Sol Ring: `game_changer` false, `legal_commander` true, `oracle_tags` not empty; an unknown id → 404.
- `/resolve`: `"Sol Ring"` → resolved by exact_name; `"fire"` → ambiguous with exactly Fire // Ice and Start // Fire;
  `"insectile aberration"` → Delver of Secrets // Insectile Aberration by face_name; `"Lightning Bolt"` → exactly Lightning Bolt;
  set `c21` + number `263` → Sol Ring by set_number; a ref with the Korvold printing id `607c1793-8e5a-4ebf-87c6-7f9c99bbd29a`
  → resolved by scryfall_id; `"Sol Rnig"` → not_found with Sol Ring among the candidates; request order preserved.
- `/combos/match`: Cauldron Familiar + Witch's Oven → `fixture-1` (2 cards) only; adding Mayhem Devil → `fixture-1` and `fixture-3`;
  Cauldron Familiar alone → none.
- `/cards/batch` with every oracle_id in the test DB (up to 100) plus one unknown id → all found, one `missing`, and the
  handler takes under 50 ms (measure around the handler call; skip the timing assertion only if `-short` is set).
- `/meta/versions` returns 5 sources and a 12-char `data_version`.
- If `TEST_DATABASE_URL` is unset, tests call `t.Skip`.
