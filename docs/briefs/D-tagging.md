# Agent D · analysis: tagging (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** give every card its baseline mechanic tags from the placeholder rules file, and load a deck's cards
with their card data and tags. Other agents build the deck maths on top of your output.

**You own:** `py/analysis/tagging.py`, `py/analysis/cards.py`, `py/analysis/tests/test_tagging.py`, `py/analysis/tests/test_cards.py`.

**Your test database:** `mtg_test_tagging` → inside Compose: `postgres://postgres:dev_postgres@db:5432/mtg_test_tagging`.

**Read first**
- `rules/keywords.yaml` (read the header comment: it defines exactly how matching works). It is a **placeholder**
  list that will be replaced later. Never hard-code keyword ids in code; everything comes from the file.
- `py/analysis/rules.py` (`load()` gives you a `Rules` object with compiled regexes; use it, don't re-parse YAML)
- `py/analysis/types.py` (`CardTag`, `DeckCard`, `EXTRA_TURN`, `MASS_LAND_DENIAL`)
- `migrations/00002_card.sql`, `migrations/00005_analysis.sql`
- `py/common/mtg_common/db.py`

**Allowed packages:** standard library, `psycopg` 3, `pyyaml` (only through `rules.py`), `pytest`.

## `py/analysis/tagging.py`

- `prepare_text(oracle_text: str, name: str) -> str`: lower-case; replace the full name and each part of
  `name.split(" // ")` (lower-cased, longest first) with `~`. `None` text → `""`.
- `tag_card(name, type_line, oracle_text, oracle_tag_slugs: set[str], rules) -> list[CardTag]`:
  for each keyword in rules order, skip it if any word in `exclude_types` appears in `type_line`;
  add `CardTag(k.id, "enabler", "regex")` if any enabler pattern matches (`pattern.search(text)`), same for payoff;
  add `CardTag(k.id, k.oracle_tag_role, "oracle_tag")` if any of `k.oracle_tags` is in `oracle_tag_slugs`.
  No duplicates. Order: rules order, then enabler before payoff, then regex before oracle_tag.
- `signals_for(type_line, oracle_text, name, oracle_tag_slugs, rules) -> set[str]`: the ids of `rules.signals`
  whose patterns match `prepare_text(...)` or whose oracle_tags intersect the slugs.
- `rebuild(conn, rules) -> dict`: one `SELECT` of every card (`oracle_id, name, type_line, oracle_text` plus
  `array_agg` of its Oracle Tag slugs via `card_oracle_tags` → `oracle_tags`), tag each card in Python, then in one
  transaction: `DELETE FROM analysis.card_mechanics`, `COPY analysis.card_mechanics (oracle_id, keyword, role, source, rules_version) FROM STDIN`,
  and upsert `analysis.mechanic_rules (rules_version, body)` with `psycopg.types.json.Jsonb(rules.body)`.
  Return `{"rules_version", "cards_tagged", "tags_written", "seconds"}`. Must take under 30 s for 35,000 cards.
- `current_rules_version(conn) -> str | None`: the `rules_version` stored in `analysis.card_mechanics` (any row), or None.
- `tags_for(conn, oracle_ids: list[str]) -> dict[str, list[CardTag]]`: read `analysis.card_mechanics` for those ids.
  Keep **one tag per (keyword, role)**: when both sources exist, keep `regex`. Sort by rules keyword order, enabler first.
  Every requested id is a key (empty list if none).

## `py/analysis/cards.py`

- `load_deck_cards(conn, inputs: list[tuple[str, int, str]], rules) -> list[DeckCard]`: `inputs` are
  `(oracle_id, qty, board)`. One query for the card data (`card.cards` + Oracle Tag slugs), then `tags_for`.
  Fill every `DeckCard` field: `mana_cost` `""` when null, `image_uris` from the jsonb, `signals` from `signals_for`.
  Keep the input order. Raise `UnknownCardError(missing_ids)` (define it in this file) if any oracle_id is not in `card.cards`.

## Acceptance (you run these)

```
bash scripts/test-db.sh mtg_test_tagging
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_tagging analysis pytest -q analysis/tests/test_tagging.py analysis/tests/test_cards.py
```

Tests must include:
- `test_prepare_text`: `"Blood Artist"` text with its own name becomes `"whenever ~ or another creature dies..."`; a split card replaces both halves.
- `test_golden_tags`: a table of at least 20 real cards read from the test DB with the keyword ids you expect, based on
  the rules file and the card's real text. Start from these (keyword ids; role in brackets where it matters):
  Viscera Seer → sac_outlet(enabler); Blood Artist → dies_trigger(payoff); Korvold, Fae-Cursed King → sac_outlet, sac_trigger, draw;
  Mayhem Devil → sac_trigger(payoff); Sol Ring → ramp; Witch's Oven → sac_outlet, makes_tokens, food; Village Rites → sac_outlet, draw;
  Bloodghast → recursion; Damnation → wipe; Toxic Deluge → wipe; Blasphemous Act → wipe; Demonic Tutor → tutor; Cultivate → ramp;
  Deadly Dispute → sac_outlet, treasure, draw; Skullclamp → dies_trigger, draw; Pitiless Plunderer → dies_trigger, treasure;
  Bitterblossom → makes_tokens; Worldly Tutor → tutor; Beast Within → removal. Assert that each expected keyword is present
  (the card may have more). If the placeholder regex clearly gets a real card wrong, do not change the rules (you can't):
  mark that row `pytest.mark.xfail(reason=...)` and list it in your report.
- `test_land_excluded`: a land with "add {G}" never gets `ramp`.
- `test_signals`: Time Warp → `extra_turn`; Armageddon → `mass_land_denial`; Sol Ring → none.
- `test_rebuild`: `rebuild()` on the test DB writes rows for at least 150 of the 212 cards, stores the rules version, and
  `tags_for` then returns one tag per (keyword, role).
- `test_load_deck_cards`: the 3 inputs Korvold (commander), Sol Ring (main), Witch's Oven (maybe) come back in order with
  correct boards, tags, `game_changer`, `legal_commander`, and an unknown id raises `UnknownCardError`.
