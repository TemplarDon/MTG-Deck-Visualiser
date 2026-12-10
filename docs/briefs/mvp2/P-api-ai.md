# Agent P · api: AI flow, reviews and Card insight (Go)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** wire the AI into the public API: queue the card pass after every new deck version, re-analyse and queue the summary when
the llm service says the card pass is ready, serve reviews and the read-only Card insight, and add AI status to the deck and system responses.

**You own:** `go/internal/api/ai.go` (new), `go/internal/api/insight.go` (new), `go/internal/api/ai_test.go` (new),
`go/internal/api/insight_test.go` (new); **delete** `go/internal/api/mvp2_stubs.go` (it holds placeholders for your four handlers);
and small edits in `go/internal/api/server.go` (add the llm client), `go/internal/api/decks.go` (fill `DeckDetail.ai`),
`go/internal/api/imports.go` and the reimport path (queue the card pass after a new version), `go/internal/api/system.go`
(add `ai` to system status), `go/internal/api/helpers_test.go` (add an llm stub), and `go/cmd/api/main.go` (`LLM_URL`, default `http://llm:8005`).

**Your test database:** `mtg_test_api_ai` → host: `postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_api_ai?sslmode=disable`.

**Read first:** `contracts/api.yaml` (new: `DeckDetail.ai`, `/decks/{id}/review` GET and POST, `/decks/{id}/cards/{oracle_id}`,
`/internal/ai-ready`, `SystemStatus.ai`, `CardInsight`, `CardPartner`), `contracts/llm.yaml`, the AI schemas in `contracts/common.yaml`,
`go/internal/gen/llmapi` (generated client), `go/internal/api/*.go` (the existing code you extend; follow its style and error helpers).

## Behaviour
- **After any new deck version** (import answers → done, reimport with changes): after the existing analysis call, `llm POST /jobs/card-pass`
  with the version's commander + main oracle_ids. Failures are logged, never returned to the user.
- **`POST /internal/ai-ready {deck_version_id}`:** 404 if the version is unknown. Re-run analysis for that version (same request the
  api already builds), then `llm POST /jobs/review` with `level: summary`, the version's `decklist_hash`, the deck name and the new
  analysis. Return 204. (Skip the review call if the version is no longer the deck's current version.)
- **`GET /decks/{id}`:** add `ai` from `llm GET /status/{version}`; llm down → `ai: {state: "failed", cards_total: 0, cards_done: 0,
  message: "The AI service isn't responding."}`. The deck still returns 200.
- **`GET /decks/{id}/review?level=summary|deep`:** `llm GET /reviews/{hash}?level=` and return its answer.
  When llm answers 404: for `summary`, queue it now (`llm POST /jobs/review`) and return that answer; for `deep`, return 200
  `{level: "deep", status: "off", message: "Not requested yet."}`. llm down → 503 with service `llm`.
- **`POST /decks/{id}/review {level}`:** `llm POST /jobs/review` → 202 with its answer.
- **`GET /decks/{id}/cards/{oracle_id}`** (`CardInsight`): 404 if the card isn't in the current version. `card` from `carddb GET /cards/{id}`;
  `in_deck` = the card's `AnalysedCard` from the current analysis; `tags` = its tags (they carry source and reason already);
  `ai` = `llm POST /cards/ai` for that id (omit when none or llm down); `removed_by_ai` = keywords in `ai.remove` with reason
  `"Judged not to apply by the AI"`; `partners` = every card sharing an edge with it in `analysis.edges`, with that card's name and score
  and the keyword ids **on this card** that link them (`keyword_a` when this card is `a`, `keyword_b` when it is `b`), sorted by score desc
  then name; `combos` = `analysis.bracket.combos` containing the card; `bracket_notes`: one sentence per badge — GC `"Game Changer: counts
  toward the Game Changers rule in Bracket check."`, COMBO `"Part of a two-card combo, which puts the deck in Bracket 4."`, MLD
  `"Mass land denial puts the deck in Bracket 4."`, XT `"Extra turn card: counts toward the extra-turn rule."`.
- **`GET /system/status`:** add `ai` from `llm GET /usage` (`enabled`, `spent_usd`, `cap_usd`); null when llm is down.

## Acceptance

```
bash scripts/test-db.sh mtg_test_api_ai
cd go && TEST_DATABASE_URL="postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_api_ai?sslmode=disable" go test ./internal/api/... -count=1
cd go && go vet ./... && go build ./...
```

All existing api tests must still pass (add the llm stub to the shared test helpers). Every response in your new tests is validated
against `contracts/api.yaml` like the existing tests do. Required:
- a completed import calls the llm stub's `/jobs/card-pass` with the commander + main ids; llm down does not break the import.
- `/internal/ai-ready` re-runs analysis (the analysis stub sees a second call) and queues a `summary` review with the deck's hash; unknown version → 404.
- `GET /decks/{id}` includes `ai` from the stub, and `state: failed` with llm down while still returning 200.
- review GET summary when llm has none → queues it; GET deep never requested → `off`; POST deep → 202 `queued`; llm down → 503 `llm`.
- Card insight for a card with an AI result: tags include an `ai` tag with its reason, `removed_by_ai` lists the AI's removals, partners
  are sorted and carry this card's linking keywords, a GC card has its bracket note; a card not in the deck → 404.
- system status includes `ai` from the stub, and `ai: null` with llm down.
