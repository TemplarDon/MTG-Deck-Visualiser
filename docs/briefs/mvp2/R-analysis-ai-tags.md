# Agent R · analysis uses the AI's tags (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** make the deck analysis use **effective tags** = baseline tags, minus the tags the AI removed, plus the tags the AI added
(with their reasons). Results then show each tag's source, including `ai`.

**You own:** `py/analysis/ai_tags.py` (new), `py/analysis/tests/test_ai_tags.py` (new), and these edits only:
`py/analysis/cards.py` (call your merge in `load_deck_cards`) and `py/analysis/service.py` (put `reason` on AI tags in the output).
Do not change any other module.

**Your test database:** `mtg_test_ai_tags` → inside Compose: `postgres://postgres:dev_postgres@db:5432/mtg_test_ai_tags`.

**Read first:** `contracts/common.yaml` (`Tag` now has source `ai` and a `reason`; `CardAITags`), `migrations/00009_llm.sql`
(`llm.card_llm_tags`, readable by analysis), `py/analysis/types.py` (`CardTag`: you cannot add fields to it; keep reasons in a
separate map), `py/analysis/cards.py`, `py/analysis/service.py`, `py/analysis/tagging.py`, `rules/llm.yaml` (`card_pass.prompt_version`).

**Allowed packages:** standard library, `psycopg` 3, `pyyaml`, `pydantic`, `pytest`.

## `ai_tags.py`
- `current_prompt_version(rules_dir) -> str`: `card_pass.prompt_version` from `rules/llm.yaml`.
- `load_ai_results(conn, cards: list[tuple[oracle_id, oracle_text]], prompt_version) -> dict[oracle_id, dict]`: rows of
  `llm.card_llm_tags` for those ids and that prompt version whose `oracle_text_hash` equals
  `hashlib.sha256((oracle_text or "").encode()).hexdigest()`; value = the `result` jsonb. A database error (for example the llm schema
  missing) → log a warning and return `{}` so analysis never fails because of the AI.
- `merge(baseline: list[CardTag], ai: dict | None, valid_keywords: set[str]) -> tuple[list[CardTag], dict[tuple[str,str], str], list[dict]]`:
  returns (effective tags, reasons keyed by (keyword, role) for AI-added tags, removed list `[{keyword, reason}]`).
  - No AI result → baseline unchanged, `{}`, `[]`.
  - `remove`: drop every baseline tag with that keyword (any role, any source); the removed list gets one entry per keyword with reason
    `"Judged not to apply by the AI"` (the card pass gives reasons only for adds).
  - `add`: for each `{keyword, role, reason}` whose keyword is in `valid_keywords` and not already present with that role, append
    `CardTag(keyword, role, "ai")` and record the reason. Unknown keywords (an older rules file) are ignored.
  - Keep rules order: sort the result by the keyword's index in the rules, then enabler before payoff.

## Wiring
- `cards.load_deck_cards(conn, inputs, rules)`: after baseline tags are loaded, call `load_ai_results` and `merge` for each card.
  Store the reasons where the service can reach them: add a module-level helper `ai_reasons_for(deck_cards) -> dict[oracle_id, dict]`
  fed by a dict you attach to the returned list via a small wrapper class `DeckCards(list)` with attributes `reasons` and `removed`
  (a `list` subclass keeps every existing caller working).
- `service.analyse`: when building `AnalysedCard.tags`, set `reason` on tags with source `ai` from those reasons. Add to the stored
  result nothing else (the contract has no new DeckAnalysis fields).
- The `rules_version` check that forces re-analysis already exists; AI results arrive later, and the api re-runs `/analyse` after the
  card pass, so no extra staleness logic is needed here.

## Acceptance

```
bash scripts/test-db.sh mtg_test_ai_tags
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_ai_tags -e DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_ai_tags analysis pytest -q analysis/tests
```

All analysis tests must pass, plus `test_ai_tags.py` with:
- `merge`: remove drops both roles of a keyword and reports it; add appends with source `ai` and its reason; an add for an unknown
  keyword is ignored; an add duplicating a baseline (keyword, role) is ignored; order follows the rules.
- `load_ai_results`: insert a row into `llm.card_llm_tags` for Sol Ring with the right text hash → returned; with a wrong hash → not
  returned; with another prompt version → not returned.
- end to end on the test DB: insert an AI result that adds `draw` to Sol Ring and removes `ramp`; `service.analyse` on a small deck
  containing Sol Ring returns Sol Ring with a `draw` tag of source `ai` and a non-empty `reason`, and no `ramp` tag.
