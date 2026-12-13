# Agent A · ingest (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** port `pipeline/scryfall_ingest.py` from SQLite to Postgres as the `ingest` service, and add
Game Changers and Commander Spellbook combos.

**You own:** `py/ingest/**` except `py/ingest/requirements.txt` (fixed). The skeleton `py/ingest/app.py`
and empty `py/ingest/__init__.py`, `py/ingest/tests/__init__.py` already exist; replace/extend them.

**Your test database:** `mtg_test_ingest` → inside Compose: `postgres://postgres:dev_postgres@db:5432/mtg_test_ingest`.

**Read first**
- `pipeline/scryfall_ingest.py` (the logic to port; keep its rules)
- `migrations/00002_card.sql`, `migrations/00003_ingest_importer.sql` (your tables; you can't change them)
- `contracts/ingest.yaml` (your HTTP API) and `py/common/mtg_common/ingest_models.py` (generated models for it)
- `py/common/mtg_common/db.py` (use `connect()`)
- `fixtures/spellbook/variants-mini.json` (real file format: `{"timestamp", "version", "variants": [...]}`)
- `docs/reference/samples/spellbook-variant.json` (one real variant)

**Allowed packages:** standard library, `httpx`, `ijson`, `psycopg` 3, `apscheduler` 3, `fastapi`, `pydantic`, `pytest`.

## Files to create

| File | Contents |
| --- | --- |
| `py/ingest/scryfall.py` | download + parse helpers ported from the script: `api_get`, `download`, `iter_records`, `card_name`, `card_oracle_id`, `card_images`, `NON_DECK_LAYOUTS`, and row builders `card_row(c)`, `name_rows(c)`, `printing_row(c)`, `tag_rows(t)`, `ruling_row(r)` that return tuples in the column order of the `card.*` tables |
| `py/ingest/spellbook.py` | `iter_variants(path)` streaming with `ijson.items(f, "variants.item")`; `combo_row(v)` and `combo_card_rows(v)` |
| `py/ingest/loader.py` | staging + COPY + validation + swap (below) |
| `py/ingest/runner.py` | `run(source="all", force=False, trigger="manual") -> int` (run id): records `ingest.ingest_runs`, downloads what changed, loads, validates, swaps, writes `card.data_versions`, then POSTs `{ANALYSIS_URL}/tags/rebuild` (log and ignore failure) |
| `py/ingest/verify.py` | `verify(conn) -> bool` printing `[PASS]`/`[FAIL]` lines, ending with `ALL CHECKS PASSED` or `SOME CHECKS FAILED` |
| `py/ingest/__main__.py` | CLI: `python -m ingest run [--source scryfall|tags|spellbook|all] [--force]` and `python -m ingest verify` |
| `py/ingest/app.py` | FastAPI: `GET /health`, `POST /runs` (202, runs in a background thread; 409 if a run is `running`), `GET /runs/latest`; starts the scheduler on startup |
| `py/ingest/scheduler.py` | APScheduler `BackgroundScheduler`: every Monday 04:00 in `TZ`; at startup, a catch-up run if the last `success` run is older than 7 days or missing |
| `py/ingest/tests/test_*.py` | tests below |

## Rules

0. **Connections:** every function that touches the database takes a psycopg connection argument. Only
   `__main__.py`, `app.py`, `runner.run()` and `scheduler.py` open connections, with `mtg_common.db.connect()`
   (`runner.run` accepts an optional `conn` so tests can pass one to the test DB).
1. **Sources** (`source` argument):
   - `scryfall` = Scryfall bulk types `oracle_cards`, `default_cards`, `rulings`
   - `tags` = Scryfall bulk type `oracle_tags`
   - `spellbook` = `https://json.commanderspellbook.com/variants.json` (about 800 MB)
   - `all` = all three
2. **Scryfall politeness** (keep from the script): User-Agent `MTGDeckVisualiser/0.1`, `Accept` header,
   exactly one call to `https://api.scryfall.com/bulk-data` per run, files from the `download_uri`/`jsonl_download_uri`
   it lists, skip a file when its `updated_at` equals `card.data_versions.bulk_updated_at` (unless `force`),
   wait 30 s and retry once on HTTP 429.
3. **Spellbook:** one GET with the same User-Agent. Skip when the file's top-level `timestamp` equals
   `card.data_versions.bulk_updated_at` for source `spellbook` (unless `force`). Read the timestamp with
   `ijson.items(f, "timestamp")` before loading. Downloads go to `BULK_DIR` (`/data/bulk`), streamed to a
   `.part` file then renamed.
4. **Card rows:** port `load_oracle_cards` exactly: skip layouts in `NON_DECK_LAYOUTS` and cards without an
   oracle_id; `name = card_name(c)`; `oracle_text` = top-level text or faces joined with `"\n//\n"`;
   `mana_cost` falls back to the first face; `colors`, `color_identity`, `keywords` as text arrays;
   `legalities` jsonb; **new:** `legal_commander = legalities.commander == "legal"`,
   **new:** `game_changer = bool(c.get("game_changer"))`; `faces` = `card_faces` or null;
   `image_uris` = top-level `image_uris` or the first face's; `raw` = the whole card JSON.
5. **Names:** exactly like the script: full name lower-cased with `is_exact = true`; each face name and each
   part of `full.split(" // ")`, minus the full name, lower-cased with `is_exact = false`. Ignore duplicates.
6. **Printings:** one row per `default_cards` record: `scryfall_id = c["id"]`, `card_oracle_id(c)`, `card_name(c)`,
   lower-case set code, collector number, lang, rarity, `released_at`, `image_uris` jsonb `{small, normal, large, png}`
   from `card_images(c)` (omit missing keys).
7. **Oracle tags:** port `load_oracle_tags`: `tags` → `card.oracle_tags (id, slug, label, type, description)`,
   `taggings` → `card.card_oracle_tags (oracle_id, tag_id, weight)`.
8. **Combos:** only variants with `status == "OK"`. `combos`: `id`, `bracket_tag = bracketTag`,
   `card_count = len(uses)`, `mana_needed = manaNeeded` (empty string → null), `produces = [p["feature"]["name"] for p in produces]`,
   `description`, `popularity`. `combo_cards`: one row per `uses[]` entry: `oracle_id = card.oracleId`,
   `quantity`, `must_be_commander = mustBeCommander`; skip entries without an oracleId; if two uses share an
   oracle_id, keep one row with the summed quantity.
9. **Staging and swap** (`loader.py`), per table group being loaded:
   - `CREATE TEMP TABLE` is not allowed across the long load, so create real staging tables:
     `CREATE TABLE card.<t>_staging (LIKE card.<t> INCLUDING DEFAULTS)` (drop first if left over).
   - Fill them with `cursor.copy("COPY card.<t>_staging (...) FROM STDIN")` and `copy.write_row(...)`.
     Pass Python lists for `text[]` columns and `psycopg.types.json.Jsonb(...)` for jsonb columns.
   - **Validate** on staging before swapping. Scryfall group: `cards` > 25,000 rows (`MIN_CARDS` env overrides,
     tests set it low); no null oracle_id in `cards`; `game_changer` count between 30 and 150 (`MIN_GC`/`MAX_GC`
     env override); `printings` > `cards`. Spellbook: `combos` > 1,000 (`MIN_COMBOS` env override).
     On failure raise `ValidationError(message)`; the run is marked `failed` and live tables are untouched.
   - **Swap** in one transaction: `TRUNCATE` the live tables of that group, `INSERT INTO card.<t> SELECT * FROM card.<t>_staging`,
     upsert `card.data_versions`, then `DROP` the staging tables. For combos, truncate `combo_cards` and `combos` together.
10. **Runs:** every run writes one `ingest.ingest_runs` row: `running` at start; at the end `success` (with
    `counts` such as `{"cards": 34664, "printings": ..., "names": ..., "game_changers": 53, "tags": ..., "card_tags": ..., "combos": ...}`),
    `skipped` (nothing changed), or `failed` (with `error`). Only one run at a time: `POST /runs` returns 409 when
    the latest run is `running` and started less than 2 hours ago.
11. **verify** (port every check in the script's `verify()` against Postgres, then add): `game changers flagged`
    (30–150), `combos loaded` (> 1,000, or skip with a note when spellbook was never loaded), and
    `printing lookup 'Sol Ring (C21) 263'`. `min_cards` from `MIN_CARDS` env (default 25,000).

## Acceptance (you run these)

Prepare once: `bash scripts/test-db.sh mtg_test_ingest`

```
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_ingest ingest pytest -q ingest/tests
```

must pass, and must include at least these tests (no network: build tiny JSONL/JSON inputs in `tmp_path`
from records in `fixtures/` or hand-written dicts; monkeypatch the download functions):
- `test_card_name_rules`: reversible `"X // X"` gives `"X"`; art_series/token/front_card are skipped; a card whose
  oracle_id is only on its faces is kept; face-name rows have `is_exact = false`.
- `test_game_changer_and_legal_commander`: a card dict with `"game_changer": true` and commander `legal` produces
  `game_changer = True`, `legal_commander = True`.
- `test_spellbook_parse`: `fixtures/spellbook/variants-mini.json` yields 4 combos (the `fixture-draft` variant is
  skipped) with the right `card_count` and `produces`.
- `test_swap_and_rollback`: load a tiny scryfall set into the test DB with low `MIN_*` overrides → live tables hold
  it; then a load that fails validation (e.g. `MIN_CARDS` set above the row count) raises and leaves the previous
  live rows untouched, and no `*_staging` tables remain.
- `test_runs_endpoint`: FastAPI `TestClient`: `POST /runs` with the runner monkeypatched returns 202 and a run;
  a second call while it is `running` returns 409.

Then also run, and paste its output: `docker compose run --rm --no-deps ingest python -m ingest --help`.

The live ingest (`python -m ingest run --source all` against the real `mtg` database) is run by the orchestrator, not you.
