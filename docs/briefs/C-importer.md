# Agent C · importer (Go)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** turn an Archidekt deck link into a `NormalisedDeck`, exactly as `contracts/importer.yaml` says.
MVP1 supports **Archidekt only**. Every other site is recognised and rejected with a clear error.

**You own:** `go/cmd/importer/**`, `go/internal/importer/**`.

**Your test database:** `mtg_test_importer` → from the host: `postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_importer?sslmode=disable`.

**Read first**
- `contracts/importer.yaml`, and `NormalisedDeck`, `CardRef`, `Error` in `contracts/common.yaml`
- `go/internal/gen/importerapi/gen.go` and `go/internal/gen/commonapi/gen.go` (generated types and server interface)
- `go/internal/platform/platform.go`
- `docs/reference/samples/archidekt-deck-29094880.json` (a real Archidekt API response)
- `fixtures/archidekt/` (`deck-public.json`, `deck-no-commander.json`, `deck-with-maybe.json`, `deck-private.json`, `not-found.json`)
- `migrations/00003_ingest_importer.sql` (`importer.fetch_cache`)

**Allowed packages:** standard library, pgx v5, the generated packages, `mtgviz/internal/platform`.

## Build

- `go/internal/importer/urls.go`: `ParseDeckURL(raw string) (site string, deckID string, err error)`.
- `go/internal/importer/archidekt.go`: the Archidekt response structs (only the fields you use) and
  `MapArchidekt(body []byte, sourceURL string) (commonapi.NormalisedDeck, error)`.
- `go/internal/importer/fetch.go`: a `Fetcher` with a configurable `BaseURL` (default `https://archidekt.com`),
  an `*http.Client` with `Timeout` (default 10 s), and an optional cache writer.
- `go/internal/importer/cache.go`: insert into `importer.fetch_cache (url, site, http_status, body)`, and delete rows
  older than 30 days once at startup.
- `go/internal/importer/server.go`: implements `importerapi.StrictServerInterface`.
- `go/cmd/importer/main.go`: `DATABASE_URL` (required), `PORT` (8003), `ARCHIDEKT_BASE_URL` (optional, for tests).

## Rules

1. **URL parsing.** Trim spaces. Accept with or without scheme (`archidekt.com/decks/1` is fine), `http`/`https`,
   `www.` or not, trailing slash, `?query` and `#fragment`. Accepted Archidekt shapes: `/decks/{id}` and
   `/decks/{id}/{slug}` where `{id}` is digits. Anything that isn't a URL → 422 `invalid_url`.
   Other known sites → 422 `unsupported_site` with `site` set: `moxfield.com` → `moxfield`, `edhrec.com` → `edhrec`,
   `tappedout.net` → `tappedout`, `deckstats.net` → `deckstats`, `mtggoldfish.com` → `mtggoldfish`, anything else → `other`.
   Messages (exact text):
   - moxfield: `Moxfield links aren't supported yet. Only Archidekt links work in this version.`
   - edhrec: `EDHREC links can't be imported. Open the deck on Archidekt and paste that link.`
   - other known site: `<Site name> links aren't supported yet. Only Archidekt links work in this version.`
   - other: `Only Archidekt deck links work in this version, like https://archidekt.com/decks/123456.`
   - an archidekt.com URL that isn't a deck page → `invalid_url`: `That Archidekt link isn't a deck page. Open the deck and copy its address.`
2. **Fetch:** `GET {BaseURL}/api/decks/{id}/` once, `User-Agent: MTGDeckVisualiser/0.1`, `Accept: application/json`,
   10 s timeout, no retries, no other headers pretending to be a browser. Store every attempt in the cache
   (http_status 0 when no response). Then:
   - 404, or JSON with `"private": true` → 422 `deck_not_public`: `This deck is private or doesn't exist. Make it public or unlisted on Archidekt and try again.`
   - timeout → 422 `fetch_timeout`: `Archidekt didn't answer within 10 seconds. Try again in a moment.`
   - any other non-200 or network error → 422 `fetch_failed`: `Couldn't read the deck from Archidekt (HTTP <status>).`
   - a body that isn't the expected JSON → 422 `fetch_failed`.
3. **Mapping** (`MapArchidekt`):
   - `name` = deck `name`; `source` = `archidekt`; `source_url` = the URL the user gave; `source_deck_id` = the id as a string;
     `edh_bracket` = deck `edhBracket` (null stays null).
   - Skip cards with a non-null `deletedAt`.
   - Each card → `CardRef{qty: quantity, name: card.oracleCard.name, scryfall_id: card.uid, oracle_id: card.oracleCard.uid,
     set: lower(card.edition.editioncode), collector_number: card.collectorNumber, site_tags: categories}`.
   - **Board:** `commander` if any of its categories equals `Commander` (case-insensitive). Otherwise `maybe` if it has at
     least one category and **every** one of its categories has `includedInDeck: false` in the deck's top-level `categories`
     list. Otherwise `main`. (Cards with no categories are `main`.)
   - Keep the order of the response.
4. `GET /sources`: archidekt `supported` (hosts `archidekt.com`, `www.archidekt.com`); moxfield, tappedout, deckstats,
   mtggoldfish `coming_later`; edhrec `coming_later` too (the UI explains it). Names: Archidekt, Moxfield, TappedOut,
   Deckstats, MTGGoldfish, EDHREC.

## Acceptance (you run these)

```
bash scripts/test-db.sh mtg_test_importer
cd go && TEST_DATABASE_URL="postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_importer?sslmode=disable" go test ./internal/importer/... -count=1 -v
cd go && go vet ./... && go build ./...
```

Tests (no internet; an `httptest.Server` replays files from `fixtures/archidekt/`) must cover:
- URL table test: at least 10 valid Archidekt forms (with/without scheme, www, slug, trailing slash, query, fragment, spaces)
  all giving the right id; and `moxfield.com/decks/abc` (unsupported_site/moxfield), `https://edhrec.com/deckpreview/x`
  (edhrec), `tappedout.net/mtg-decks/x/` (tappedout), `https://example.com/decks/1` (other), `archidekt.com/search/decks`
  (invalid_url), `not a url` (invalid_url).
- `deck-public.json` → 1 commander (Korvold, Fae-Cursed King, oracle_id `9ae669dd-7e60-4649-b96e-35da28be641a`),
  quantities over commander + main sum to 100, no maybe cards, every ref has scryfall_id and oracle_id.
- `deck-with-maybe.json` → exactly 2 maybe cards, commander + main sum to 98.
- `deck-no-commander.json` → 0 commander cards.
- `deck-private.json` and a 404 answer → `deck_not_public`.
- A server that sleeps longer than the timeout → `fetch_timeout` (set the timeout to 200 ms in the test).
- The full HTTP handler: `POST /fetch` with the public fixture returns 200 and valid JSON; with a Moxfield URL returns 422
  with `error.site = "moxfield"`; each fetch writes one `importer.fetch_cache` row (skip the DB part if `TEST_DATABASE_URL` is unset).
