# Agent Q2 · llm service AI logic (Python)

Read `docs/briefs/STANDING-RULES.md` first and follow it. Its "never edit" list also covers `py/llm/types.py`,
`py/llm/config.py`, `rules/llm.yaml` and `contracts/llm.yaml`.

**Goal:** the two AI tasks: the **card pass** (check each card's mechanic tags) and the **deck review** (summary and deep).
Pure logic behind Protocols: you never open a database or HTTP connection yourself. Agent Q1 builds the client, database
and worker at the same time and calls your two entry points.

**You own:** `py/llm/card_pass.py`, `py/llm/review.py`, `py/llm/prompts.py`, `py/llm/keywords.py`,
`py/llm/tests/fakes.py`, `py/llm/tests/test_card_pass.py`, `py/llm/tests/test_review.py`, `py/llm/tests/test_prompts.py`.

**No database for you.** Tests use fakes of `LLMClient`, `Repo` and `Budget` (write them in `tests/fakes.py`).

**Read first:** `py/llm/types.py`, `py/llm/config.py`, `rules/llm.yaml`, `rules/keywords.yaml` (the tag list the AI may use;
it will be replaced by a longer list, so read it at run time and hard-code nothing), the `CardAITags`, `DeckReview`,
`ReviewSection` and `DeckAnalysis` schemas in `contracts/common.yaml`, and `docs/reference/backend-plan.md` section 4c (the intent of these prompts).

**Allowed packages:** standard library, `pydantic`, `pyyaml`, `pytest`.

## `keywords.py`
`load_keywords(rules_dir) -> list[Keyword]` from `rules/keywords.yaml`: id, name, definition, and allowed roles
(`enabler` if it has enabler patterns, oracle_tag_role enabler, or `types_role` enabler; `payoff` likewise; if none, both).

## `prompts.py` (keep prompts short and narrow; bump nothing, versions come from settings)
- `card_system_prompt(keywords) -> str`: "You check mechanic tags for Magic: The Gathering cards played in Commander. For each
  card, say which baseline tags are correct (confirm), which are wrong (remove), and which tags from the list below are missing
  (add). Use only keyword ids from the list. Role is enabler (makes the resource or event happen) or payoff (benefits when it
  happens). Give each added tag a reason of 15 words or fewer. Write one plain sentence note on what the card does in Commander.
  Mark confidence low when the card's text is ambiguous for a tag." Then one line per keyword: `id: name - definition (roles)`.
  The text must be identical for identical keyword lists (so providers can cache it).
- `card_user_message(cards: list[CardInput]) -> str`: compact JSON array of `{oracle_id, name, type_line, oracle_text, baseline}`.
- `card_schema(keyword_ids) -> dict`: strict JSON Schema for `{"cards": [{"oracle_id", "confirm": [id], "remove": [id],
  "add": [{"keyword", "role", "reason"}], "note", "confidence": "high"|"low"}]}` with keyword ids as an `enum`,
  `additionalProperties: false` everywhere and every property required (strict mode).
- `review_system_prompt(level)`, `review_user_message(deck_name, analysis: dict) -> str` and `review_schema(level) -> dict`:
  "Explain this Commander deck to its owner using only the analysis provided. Do not invent numbers that are not in the analysis."
  Input: deck name, stats, bracket (estimate, reasons), power (score and sub-scores), themes with card names, top 15 cards by
  synergy score with their keywords, health checks. Output `{"sections": [{"heading", "body"}]}`.
  Summary = exactly 4 sections: "Game plan", "How the themes fit", "Key engines and combos", "Three weak spots".
  Deep = those 4 plus "Cuts and adds toward your target bracket" (card-by-card suggestions, each with a one-line reason; adds
  must be real card names and are suggestions, not certainties) and "Mulligan and early turns".

## `card_pass.py`: `run_card_pass(payload, *, settings, repo, client, budget, job_id) -> dict`
1. `ids = payload["oracle_ids"]`; `cards = repo.load_cards(ids)`; drop cards whose stored result for
   `settings.card_prompt_version` has the same `oracle_text_hash` (`repo.current_card_results`).
2. In batches of `settings.batch_size`: `budget.check("card")`, call `client.chat_json(model=settings.models["card"], ...)`,
   `budget.record("card", ...)`.
3. **Validate** each returned card: oracle_id is one of the batch; every keyword id is in the list; every add role is allowed for
   that keyword; `remove` ids are in the card's baseline; reasons ≤ 15 words (trim to 15 if longer). Cards missing from the answer,
   failing validation, or marked `confidence: "low"` go to an escalation list.
4. Escalation: if any, `budget.check("escalation")` (on `BudgetExceeded`, keep the cheap answers for low-confidence cards and skip
   the invalid ones), one batch call with `settings.models["escalation"]`, validate the same way; still invalid → skip that card.
5. Save each valid card with `repo.save_card_result(result, oracle_text_hash, model)` where `result` is a `CardAITags` dict
   (`oracle_id, model, prompt_version, confirm, remove, add, note, confidence, created_at` ISO UTC).
6. Return `{"checked": n_sent, "saved": n_saved, "escalated": n_escalated, "skipped": n_skipped}`.
`BudgetExceeded` from the first `check("card")` propagates (the worker marks the job over_budget); results already saved stay.

## `review.py`: `run_review(payload, *, settings, repo, client, budget, job_id) -> dict`
`level = payload["level"]`; purpose `summary` or `deep`; if `repo.get_review(hash, level, settings.review_prompt_version)` exists,
return it; else `budget.check(purpose)`, one call with `settings.models[purpose]` and `max_output_tokens` 1500 (summary) / 4000 (deep),
`budget.record`, check the section headings match the required list in order (else `LLMError`), `repo.save_review(...)`, return `{"sections": n}`.

## Acceptance

```
docker compose run --rm --no-deps llm pytest -q llm/tests/test_card_pass.py llm/tests/test_review.py llm/tests/test_prompts.py
```

Required tests (fakes only):
- prompts: system prompt lists every keyword id in `rules/keywords.yaml` and is identical across two calls; the card schema enum equals
  those ids; strict schema has `additionalProperties: false` at every object level.
- card pass: 60 cards with batch size 25 → 3 calls; cards with a current result are not sent; an answer with an unknown keyword or a
  wrong role is escalated; a low-confidence card is escalated and the escalation answer is saved; escalation `BudgetExceeded` keeps the
  cheap low-confidence answer and skips the invalid card; usage recorded once per call with the right purpose; saved results validate
  as `CardAITags` from `mtg_common.llm_models`.
- review: cached review is returned without a call; summary sections must be the 4 headings in order (wrong order → `LLMError`);
  deep uses `models["deep"]` and 6 sections; the user message contains no numbers that are not in the analysis input (check that the
  power score and bracket from the input appear in it, and that the message is built only from the analysis dict).
