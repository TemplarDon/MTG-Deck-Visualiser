# Remove the deep review

Dec 31, 2026. Plan, not built.

## Why

The deep review was not insightful enough to keep. It also picks "adds" with no list of candidates, so any card it names comes from the model's memory and nothing checks it. That breaks the rule that cards come from tools and searches, never from what the model remembers.

The summary review stays. It is made automatically after the card pass and shown in the AI summary panel.

## Decisions (Donovan, Dec 31, 2026)

| Question | Decision |
| --- | --- |
| The chat borrowed `LLM_DEEP_MODEL` when `LLM_CHAT_MODEL` was blank | `LLM_DEEP_MODEL` goes away. `LLM_CHAT_MODEL` becomes required, like the other model settings. `.env` gets `LLM_CHAT_MODEL=gpt-6.2-sol` |
| Stored deep reviews and jobs (1 review and 3 jobs in live) | A new migration deletes them. `llm.usage` rows with purpose `deep` stay as cost history |

## Shape after the change

- The review has one level, `summary`. To keep the change small, the `level` field stays in the gateway API, in `DeckReview` and in `llm.deck_reviews`, but its only allowed value is `summary`.
- The hub's `POST /decks/{deck_id}/review` was only used by the deep review button, so it is removed. `GET /decks/{deck_id}/review` loses its `level` query parameter.
- The gateway's `POST /jobs/review` and `GET /reviews/{decklist_hash}` stay for the summary.

## Changes

### 1. Contracts, then regenerate

| File | Change |
| --- | --- |
| `contracts/common.yaml:859` | `DeckReview.level` enum `[summary]` |
| `contracts/ai-gateway-service.yaml:59, 183` | Review job `level` and `GET /reviews` `level` enum `[summary]` |
| `contracts/ai-gateway-service.yaml:274` | Status `models` description: card, escalation, summary (no deep) |
| `contracts/hub-api-server.yaml:271-295` | Remove `requestReview` (`POST /decks/{deck_id}/review`); remove the `level` query parameter from `GET`; update the description |

Then run `scripts/gen.sh`. This rewrites `libs/go-contracts/*`, `mtg_common/*_models.py` and `services/web-app/src/api/schema.d.ts`; never edit those by hand.

### 2. AI gateway (`services/ai-gateway-service/llm`)

| File | Change |
| --- | --- |
| `config.py` | `PURPOSES = ("card", "escalation", "summary")`. Replace `LLM_DEEP_MODEL` with `LLM_CHAT_MODEL` in `REQUIRED`, and read it straight into `chat_model` with no fallback. Update the docstring list of variables |
| `prompts.py` | Remove `DEEP_HEADINGS` and the `deep` branch of `review_headings()`. The module docstring still says "two AI tasks"; fix it while there |
| `review.py` | The model is always `settings.models["summary"]`; remove the "summary or deep" comment |
| `app.py:53, 208` | `Literal["summary"]` for both review endpoints |
| `types.py:12`, `usage.py:12` | Remove `deep` from `PURPOSES`, so new usage can't be logged under it. The database constraint keeps allowing `deep` for old rows |
| `store.py` | No change: `level` stays a column |
| `worker.py:81` | No change: it already only follows the summary |

### 3. Hub API (`services/hub-api-server/api/ai.go`)

- Remove `levelDeep`, the deep branch of `GetReview` ("Not requested yet."), and the whole `RequestReview` handler.
- `GetReview` always asks for `levelSummary`. `validReviewLevel` is no longer needed.
- `sendReview` and `llmReview` keep their level argument, always `summary`, or drop it if that reads more simply.

### 4. Web app (`services/web-app`)

| File | Change |
| --- | --- |
| `src/components/deck/AIReview.tsx` | Remove the deep review hook, button ("Deep review (uses a larger model)"), busy text, error note and sections. Only the summary panel remains. Update the doc comment |
| `src/api/client.ts:137-139, 164` | `getReview(id)` with no level; remove `requestReview`; `level: "summary"` |
| `mock/server.mjs` | Remove the `deep` state, the `?level=deep` branch, the `POST /review` handler and the header comment line |
| `tests/deck-ai.spec.ts:22` | Remove the "Deep review shows its sections" test. Add a check that no deep review button is shown |

### 5. Database (new migration `db/migrations/00019_remove_deep_review.sql`)

```sql
DELETE FROM llm.deck_reviews WHERE level = 'deep';
DELETE FROM llm.jobs WHERE kind = 'review' AND payload->>'level' = 'deep';
ALTER TABLE llm.deck_reviews DROP CONSTRAINT <level check>;   -- name from \d llm.deck_reviews
ALTER TABLE llm.deck_reviews ADD CONSTRAINT deck_reviews_level_check CHECK (level = 'summary');
-- llm.usage_purpose_check is left as it is: old 'deep' rows are cost history.
```

Old migrations are not edited. The migrate image copies migrations in, so run `docker compose build migrate` before tests that need it. The delete can't be undone apart from the daily backup.

### 6. Config and scripts

| File | Change |
| --- | --- |
| `.env.example:20, 26-27` | Remove `LLM_DEEP_MODEL`. Move `LLM_CHAT_MODEL` into the required model list, still noting that the provider must support the Responses API |
| `docker-compose.yml:116, 120-122` | Remove `LLM_DEEP_MODEL`; update the chat comment |
| `scripts/chat-trial/run.py:131` | The default models to compare are `LLM_SUMMARY_MODEL` and `LLM_CHAT_MODEL` |
| `.env` (Donovan's, not in git) | Remove `LLM_DEEP_MODEL`; add `LLM_CHAT_MODEL=gpt-6.2-sol` |

### 7. Tests

| File | Change |
| --- | --- |
| `llm/tests/conftest.py` | Replace `LLM_DEEP_MODEL` with `LLM_CHAT_MODEL` in the test environment |
| `llm/tests/test_config.py` | Models without `deep`. Add a test that the AI is off and names `LLM_CHAT_MODEL` when it is blank |
| `llm/tests/test_review.py:70-82` | Remove the deep review tests |
| `llm/tests/test_prompts.py:79, 95` | Only the summary has headings. Asking for `deep` raises an error |
| `llm/tests/test_app.py:227-233` | Remove the deep job test. Add a test that `level=deep` is rejected (422) |
| `llm/tests/test_store.py:88, 163-170`, `test_worker.py:110` | Use summary jobs or a second hash instead of `deep` |
| `llm/tests/test_chat_store.py:118` | Keep: it shows old `deep` usage rows still count. Rename the test if it no longer reads right |
| `hub-api-server/api/ai_test.go:186-300` | Remove the POST and `?level=deep` tests. Keep the summary GET tests |
| `hub-api-server/api/helpers_test.go:457, 494` | The fake gateway stays; check it no longer expects a deep level |

Run everything with `bash scripts/test-all.sh`.

### 8. Docs

| File | Change |
| --- | --- |
| `docs/developer-guide.md:41` | "card checks and summary reviews" |
| `docs/developer-guide.md:152` | The required AI settings list `LLM_CHAT_MODEL`, not `LLM_DEEP_MODEL` |
| `docs/chat-design.md:370` | `LLM_CHAT_MODEL` is required; no fallback |
| `docs/README.md` | Add this plan under upcoming work. Another thread has uncommitted changes to this file, so add the line only after that work is committed |

Archived docs are history and stay as they are.

## Order

1. Contracts and `scripts/gen.sh`
2. Gateway, hub and web app code, with their tests
3. Migration, `.env.example`, compose, script
4. `bash scripts/test-all.sh`
5. Docs
6. Commit locally with explicit file paths. Donovan pushes
7. Live, only with Donovan's OK: update `.env`, then `docker compose up -d --build`. The migration runs, and the gateway reads the new model setting

## Checks after going live

- The Deck page's AI summary panel shows the summary and no deep review button.
- `GET /api/v1/decks/{id}/review` returns the summary. `POST` to the same path returns 405 or 404.
- The chat still answers, and new `llm.usage` rows for it show model `gpt-6.2-sol`.
- If `LLM_CHAT_MODEL` is missing from `.env`, the AI off message names it.
- `llm.deck_reviews` has no `deep` rows.

## Out of scope

- The summary review itself (whether it should move to the card model).
- Making the chat pick cards only from searches: the oracle tag filter for `search_cards`, the evidence rule in `check.py`, and storing which search found each card. That is a separate plan.
