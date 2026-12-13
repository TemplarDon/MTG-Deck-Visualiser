# Agent F · analysis: bracket and power (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it.

**Goal:** estimate the Commander Bracket with card-level reasons, compare it with the owner's target, give each card its
badges, and compute the rule-based power score. Pure functions (no database, no HTTP).

**You own:** `py/analysis/bracket.py`, `py/analysis/power.py`, `py/analysis/tests/test_bracket.py`, `py/analysis/tests/test_power.py`.

**No database for you.** Tests run in the container without a test DB.

**Read first**
- `py/analysis/types.py` (`DeckCard`, `DeckCombo`, `EXTRA_TURN`, `MASS_LAND_DENIAL`) and `py/analysis/rules.py` (`load_power_weights()`)
- `py/common/mtg_common/analysis_models.py`: outputs `Bracket`, `BracketRule`, `Combo`, `Power`, `PowerSubscore`, `Band`,
  `Intent`, `AnalysisSettings`, `Badge`; read their descriptions in `contracts/common.yaml`
- `rules/power-weights.yaml`
- `docs/reference/mockups/V4Deck.dc.html` (the Bracket check panel and Power panel show the wording)

**Allowed packages:** standard library, `pydantic`, `pytest`.

## Definitions

- **Deck cards** = `board` commander or main. Maybe-board cards never count.
- Bracket names: 1 Exhibition, 2 Core, 3 Upgraded, 4 Optimized, 5 cEDH.

## `py/analysis/bracket.py`

`estimate(cards, combos: list[DeckCombo], intent: Intent, settings: AnalysisSettings) -> Bracket`

Build five `BracketRule`s, in this order (`value` is a short count like `"4 cards"` or `"none"`; `oracle_ids` sorted by card name):

| id | name | floor and status |
| --- | --- | --- |
| `game_changers` | Game Changers | deck cards with `game_changer`. 0 → floor null, `clear`; 1–3 → floor 3, `raises`; 4+ → floor 4, `raises` |
| `mass_land_denial` | Mass land denial | cards with signal `MASS_LAND_DENIAL`. 0 → null `clear`; any → floor 4 `raises` |
| `extra_turns` | Extra turns | cards with signal `EXTRA_TURN`. 0 → null `clear`; count ≥ `settings.extra_turn_threshold` → floor 4 `raises`; otherwise floor 3 `raises` |
| `two_card_combos` | Two-card combos | combos with `card_count == 2`. none → null `clear`; any → floor 4 `raises`; `oracle_ids` = their cards. Mention 3+ card combos in `detail` only |
| `legality` | Commander legality | deck cards with `legal_commander == False`. none → null `clear`; any → null floor, status `fail` |

`detail` is one plain sentence, e.g. `"4 Game Changers. Bracket 3 allows up to 3."`, `"No mass land denial."`.

Estimate:
1. `estimate = max(rule floors that are not null, default 2)`.
2. If no rule raised anything and `intent.target_bracket == 1`, `estimate = 1`.
3. Intent can only raise: `win_turn == "by_4"` → at least 4; `is_cedh is True` → 5. Otherwise the estimate is capped at 4.
4. `estimate_name` from the table above.

Target: `target = intent.target_bracket` (may be None). `over_by = max(0, estimate - target)` (0 when no target).
`cards_to_cut` = oracle_ids from every rule whose `floor` is greater than the target (empty when no target or not over), no duplicates, sorted by name.

`combos` = every input combo as a `Combo` model (`oracle_ids` as a list). `source = "rules"`.

`unknowns` (sentences), add each that applies:
- `win_turn` is None → `"Your typical win turn."`
- any combo and `combo_timing` is None → `"When you go for the combo."`
- `is_cedh` is None and estimate ≥ 4 → `"Whether it's built for competitive (cEDH) play."`

`badges(cards, combos) -> dict[str, list[Badge]]` for every card (maybe-board too): `GC` if `game_changer`; `COMBO` if in a
two-card combo; `MLD` / `XT` from signals. Order GC, COMBO, MLD, XT.

## `py/analysis/power.py`

`score(cards, combos, bracket_estimate: int, weights: dict) -> Power` where `weights` is `load_power_weights()`.
Use deck cards only, counting each distinct card once (ignore qty). Keyword checks use `card.keywords()`.

| id | name | value (0–10, then rounded to 1 decimal) | drivers |
| --- | --- | --- | --- |
| `speed` | Speed | curve part: 10 at avg mana value ≤ `best`, 0 at ≥ `worst`, linear between (avg over non-land deck cards, unweighted); plus `ramp_per_card` × ramp cards; cap 10 | the ramp cards |
| `consistency` | Consistency | `tutor_per_card` × tutor cards + `draw_per_card` × draw cards; cap 10 | tutors first, then draw |
| `interaction` | Interaction | `removal_per_card` × removal + `wipe_per_card` × wipe; cap 10 | removal, then wipes |
| `win_power` | Win power | `two_card_combo` × two-card combos + `other_combo` × 3+-card combos + `game_changer` × GCs + `payoff_density` × (cards with any payoff tag / non-land deck cards); cap 10 | combo cards, then GCs, then payoffs |
| `mana_base` | Mana base | lands (weighted by qty) inside `land_range` → 10, else 10 − 2 × distance to the range, floor 0 | none (empty list) |
| `resilience` | Resilience | `recursion_per_card` × recursion cards; cap 10 | recursion cards |

Drivers: up to 5 oracle_ids. `raw_score` = weighted average `sum(v × w) / sum(w)`, 1 decimal. `band` from
`weights["bands"][bracket_estimate]`. `score` = `raw_score` clamped to the band, 1 decimal. `source = "rules"`.

## Acceptance (you run these)

```
docker compose run --rm --no-deps analysis pytest -q analysis/tests/test_bracket.py analysis/tests/test_power.py
```

Build small `DeckCard` lists in the tests (a helper that makes N plain creature cards plus lands to reach 100). Tests must include:
- 0 GCs, no signals, no combos → estimate 2 `Core`, every rule `clear`.
- 2 GCs → 3; 4 GCs → 4 with all 4 in the rule's `oracle_ids`.
- a two-card combo → 4; a three-card combo only → 2 with the combo mentioned in that rule's `detail`.
- 1 extra-turn card with threshold 2 → 3; 2 cards → 4; 2 cards with threshold 3 → 3.
- 1 MLD card → 4.
- an illegal card → `legality` status `fail`, estimate unchanged.
- target 3 with 4 GCs → `over_by == 1` and `cards_to_cut` are the 4 GCs; target 4 → `over_by == 0`, no cuts.
- `is_cedh=True` lifts 4 to 5; `win_turn="by_4"` lifts 2 to 4; a target of 1 with no raises gives estimate 1; nothing ever lowers a floor.
- `unknowns` contains the win-turn sentence when `win_turn` is None.
- `badges`: a GC that is also in a two-card combo gets `["GC", "COMBO"]`; a maybe-board GC still gets `GC`.
- power: for every bracket 1–5, `band.min <= score <= band.max`; editing a weight (e.g. `win_power` weight 5.0) changes `raw_score`;
  `mana_base` is 10 at 36 lands and 6 at 32 lands; sub-scores never exceed 10; ids and names match the table.
- outputs are Pydantic model instances that `.model_dump(mode="json")` cleanly.
