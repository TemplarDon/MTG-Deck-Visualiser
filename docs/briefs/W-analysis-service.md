# Agent W · analysis service wrapper (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** wire the finished analysis modules into the FastAPI service described in `contracts/analysis.yaml`.
All the maths already exists and is tested; your job is to load data, call the modules in order, store and serve the result.

**You own:** `py/analysis/app.py`, `py/analysis/service.py`, `py/analysis/tests/test_service.py`, `py/analysis/tests/test_app.py`.

**Your test database:** `mtg_test_analysis` → inside Compose: `postgres://postgres:dev_postgres@db:5432/mtg_test_analysis`.

**Read first**
- `contracts/analysis.yaml` and the `DeckAnalysis`, `AnalysedCard`, `FocusGraph`, `KeywordDef` schemas in `contracts/common.yaml`
- `py/common/mtg_common/analysis_models.py` (generated: `AnalyseRequest`, `DeckAnalysis`, `AnalysedCard`, `KeywordDef`, `Combo`, ...)
- `py/common/mtg_common/db.py`
- The modules you call (read their signatures, don't change them):
  `py/analysis/rules.py` (`load`, `load_power_weights`), `py/analysis/types.py`, `py/analysis/tagging.py` (`rebuild`, `current_rules_version`),
  `py/analysis/cards.py` (`load_deck_cards`, `UnknownCardError`), `py/analysis/deck.py` (`card_group`, `stats`, `health`),
  `py/analysis/synergy.py` (`edges`, `link_counts`, `scores`, `keyword_map`, `focus`), `py/analysis/themes.py` (`themes`),
  `py/analysis/bracket.py` (`estimate`, `badges`), `py/analysis/power.py` (`score`)
- `migrations/00005_analysis.sql` (`analysis.deck_analysis`), `migrations/00002_card.sql` (`card.combos`, `card.combo_cards`, `card.data_versions`)

**Allowed packages:** standard library, `fastapi`, `pydantic`, `psycopg` 3, `pytest`, `httpx` (FastAPI `TestClient`).

## `py/analysis/service.py`

- `data_version(conn) -> str`: exactly carddb's rule: first 12 hex chars of sha256 of the lines `"<source>=<bulk_updated_at>"`
  for every `card.data_versions` row sorted by source (byte order), joined by `"\n"`; `"none"` when the table is empty.
  (bulk_updated_at null → empty string after `=`.)
- `matched_combos(conn, oracle_ids) -> list[DeckCombo]`: combos whose `combo_cards` are all in `oracle_ids` (one SQL query with
  `GROUP BY combo_id HAVING count(*) FILTER (WHERE oracle_id = ANY(%s)) = count(*)`), sorted by `card_count`, then `id`.
- `analyse(conn, request: AnalyseRequest, rules, weights) -> DeckAnalysis`:
  1. `cards = load_deck_cards(conn, [(c.oracle_id, c.qty, c.board.value) for c in request.cards], rules)`
  2. deck ids = commander + main oracle_ids; `combos = matched_combos(conn, deck_ids)`
  3. `e = synergy.edges(cards, rules)`; `links = synergy.link_counts(cards, e)`; `sc = synergy.scores(links, cards)`
  4. `b = bracket.estimate(cards, combos, request.intent, request.settings)`; `badge_map = bracket.badges(cards, combos)`
  5. `p = power.score(cards, combos, b.estimate, weights)`
  6. Build `AnalysedCard` for **every** card (maybe-board too): fields from the `DeckCard`, `group = deck.card_group(card)`,
     `tags` from `card.tags`, `links`/`score` from the maps (0 when absent), `badges` from `badge_map`.
  7. `keywords` = one `KeywordDef` per rules keyword (id, name, abbr, color, engine, definition).
  8. Assemble `DeckAnalysis` with `deck_version_id`, `rules_version = rules.version`, `data_version(conn)`, `computed_at` (UTC now),
     `stats = deck.stats(cards)`, `edges = e`, `keyword_map`, `themes`, `health = deck.health(cards, stats)`, `bracket = b`, `power = p`.
  9. Upsert `analysis.deck_analysis (deck_version_id, rules_version, data_version, result, computed_at)` with
     `result = Jsonb(analysis.model_dump(mode="json"))`, commit, return the model.
- `get_analysis(conn, deck_version_id) -> DeckAnalysis | None` (validate the stored JSON with `DeckAnalysis.model_validate`).
- `ensure_tags(conn, rules) -> None`: if `tagging.current_rules_version(conn)` differs from `rules.version` (or is None), run
  `tagging.rebuild(conn, rules)` and commit.

## `py/analysis/app.py`

FastAPI app titled `analysis`. Load `rules = rules.load()` and `weights = rules.load_power_weights()` once at import.
Open a new connection per request with `mtg_common.db.connect()` (close it after; `DATABASE_URL` env). On startup, call
`ensure_tags` in a background thread (log the result; don't crash the app if the DB isn't ready).

| Route | Behaviour |
| --- | --- |
| `GET /health` | `{"status":"ok"}` |
| `POST /analyse` | body `AnalyseRequest` → 200 `DeckAnalysis` JSON. Before analysing, `ensure_tags` (cheap when current). `UnknownCardError` → 422 `{"error":{"code":"validation_failed","message":"Unknown card ids: ..."}}` |
| `GET /analysis/{deck_version_id}` | stored result, or 404 `{"error":{"code":"not_found","message":"This deck version hasn't been analysed yet."}}` |
| `GET /analysis/{deck_version_id}/focus?oracle_id=&depth=1` | load the stored result, rebuild `DeckCard`-like inputs **from the stored result** (no re-analysis): use `result.cards` (board, type_line → for `is_land`, tags) and `result.edges`; call `synergy.focus`. 404 when not analysed or when `focus` raises `KeyError` (`"That card isn't in this deck's synergy graph."`). depth outside 1–2 → 422 |
| `GET /cards/{oracle_id}/tags` | `tagging.tags_for(conn, [oracle_id], rules)` → `{oracle_id, rules_version, tags}` |
| `POST /tags/rebuild` | `tagging.rebuild(conn, rules)` → its dict |

All error bodies use `{"error": {"code", "message"}}` (FastAPI's default `{"detail": ...}` must not leak: add exception handlers for
`HTTPException` and `RequestValidationError` that return this shape, with code `validation_failed` for 422).

## Acceptance (you run these)

```
bash scripts/test-db.sh mtg_test_analysis
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_analysis -e DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_analysis analysis pytest -q analysis/tests
```

All analysis tests (including the other agents') must pass. Your tests must include:
- `test_analyse_korvold_sample`: read `fixtures/archidekt/deck-public.json` (mounted at `/app/fixtures`), build the request from its
  cards (`card.oracleCard.uid`, `quantity`, board `commander` when its categories contain `Commander`, else `main`), intent all null,
  `extra_turn_threshold` 2. Call `service.analyse` on the test DB: it returns a `DeckAnalysis` that round-trips through
  `DeckAnalysis.model_validate(result.model_dump(mode="json"))`, `stats.total_cards == 100`, the commander card has group `Commander`,
  `len(keywords) == 12`, a row exists in `analysis.deck_analysis`, and the call takes under 1 s (after tags are built).
- `test_data_version`: 12 hex chars on the fixture DB; `"none"` after deleting `card.data_versions` inside a rolled-back transaction.
- `test_matched_combos`: Cauldron Familiar + Witch's Oven ids → `fixture-1`; adding Mayhem Devil → `fixture-1` and `fixture-3`.
- `test_app_routes` (FastAPI `TestClient`): POST /analyse 200; GET /analysis/{id} 200 and an unknown id 404 with the error shape;
  focus on the commander 200 (`rank >= 1`) and on a land 404; an unknown card in /analyse → 422 with `validation_failed`;
  GET /cards/{sol ring id}/tags includes `ramp`.
