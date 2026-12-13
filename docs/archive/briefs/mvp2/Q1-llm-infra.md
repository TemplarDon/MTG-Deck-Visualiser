# Agent Q1 · llm service infrastructure (Python)

> **Superseded in part (2026-12-10):** the spend cap, prices and `budget.py` were removed at Donovan's request. Every provider setting is now required in `.env` with no defaults; token counts are logged by `usage.py`.

Read `docs/briefs/STANDING-RULES.md` first and follow it. Its "never edit" list also covers `py/llm/types.py`,
`py/llm/config.py`, `rules/llm.yaml` and `contracts/llm.yaml`.

**Goal:** the plumbing of the `llm` service: an OpenAI-compatible client, the spend budget, the database layer,
the job worker and the HTTP API in `contracts/llm.yaml`. Agent Q2 writes the AI logic (`card_pass.py`, `review.py`)
at the same time; you call it through the functions named below and never edit its files.

**You own:** `py/llm/client.py`, `py/llm/budget.py`, `py/llm/store.py`, `py/llm/worker.py`, `py/llm/app.py`,
`py/llm/tests/test_client.py`, `py/llm/tests/test_budget.py`, `py/llm/tests/test_store.py`, `py/llm/tests/test_worker.py`,
`py/llm/tests/test_app.py`, `py/llm/tests/conftest.py`.

**Your test database:** `mtg_test_llm` → inside Compose: `postgres://postgres:dev_postgres@db:5432/mtg_test_llm`.

**Read first:** `py/llm/types.py` (the Protocols you implement), `py/llm/config.py` (`load()` → `Settings`),
`rules/llm.yaml`, `contracts/llm.yaml`, the AI schemas at the end of `contracts/common.yaml`,
`py/common/mtg_common/llm_models.py` (generated Pydantic models), `migrations/00009_llm.sql`, `py/common/mtg_common/db.py`.

**Allowed packages:** standard library, `httpx`, `psycopg` 3, `fastapi`, `pydantic`, `pyyaml`, `pytest`.

## `client.py`: `OpenAICompatClient(settings)` implements `LLMClient`
- `POST {base_url}/chat/completions` with header `Authorization: Bearer {api_key}`, JSON body
  `{"model", "messages": [{"role":"system","content":system},{"role":"user","content":user}],
  "response_format": {"type":"json_schema","json_schema":{"name":schema_name,"schema":schema,"strict":true}},
  "max_completion_tokens": max_output_tokens}`. Timeout 120 s.
- If the provider answers 400 and the error text mentions `response_format` or `json_schema`, retry once with
  `"response_format": {"type": "json_object"}` and the schema appended to the system prompt as
  `"Reply with one JSON object matching this JSON Schema:\n" + json.dumps(schema)` (for providers without strict schemas).
- 429 and 5xx: retry up to 3 times, waiting 2 s, 8 s, 30 s (honour a `Retry-After` header when present). Network errors: same.
  Anything else, or the retries running out → `LLMError` with the status and a short body excerpt.
- Parse `choices[0].message.content` with `json.loads` (strip ``` fences if present); not a JSON object → `LLMError`.
- Usage from `usage.prompt_tokens`, `usage.completion_tokens`, `usage.prompt_tokens_details.cached_tokens` (missing → 0).
- The API key never appears in logs or exceptions.

## `budget.py`: `DbBudget(conn_factory, settings)` implements `Budget`
- `month_spend()`: sum of `llm.usage.cost_usd` for the current UTC month.
- `check(purpose)`: raise `BudgetExceeded` when spend ≥ cap; for `escalation` and `deep` also when spend ≥
  `cap * expensive_stop_ratio`.
- `record(...)`: cost = (input − cached) × price.input + cached × price.cached_input + output × price.output, all per
  1,000,000 tokens, using `settings.price(model)`; insert into `llm.usage`; return the cost.

## `store.py`: `DbRepo(conn_factory)` implements `Repo`, plus the job queue
- `load_cards`: `card.cards` rows (name, type_line, oracle_text or '') and `analysis.card_mechanics` baseline tags
  (`[{"keyword","role","source"}]`); `oracle_text_hash` = `hashlib.sha256(text.encode()).hexdigest()`.
- Card results, reviews: as the Protocol docstrings say (`ON CONFLICT ... DO UPDATE`).
- Jobs: `enqueue(kind, deck_version_id, payload) -> int`; `claim_next() -> Job | None` using
  `SELECT ... WHERE status='queued' ORDER BY created_at LIMIT 1 FOR UPDATE SKIP LOCKED` then mark `running`,
  `started_at`, `attempts+1`; `finish(job_id, status, error=None)`; `latest_job(deck_version_id, kind, level=None)`;
  `reset_stuck()` sets `running` jobs older than 15 minutes back to `queued` (call at startup).

## `worker.py`
- `Worker(settings, repo, budget, client)` with `run_forever(stop_event)`: loop `claim_next()`; when none, sleep 2 s.
- Dispatch: `card_pass` → `card_pass.run_card_pass(job_payload, settings=..., repo=..., client=..., budget=..., job_id=...)`;
  on success POST `{"deck_version_id": n}` to `{settings.api_url}/api/v1/internal/ai-ready` (timeout 30 s; log failures, never raise).
  `review` → `review.run_review(job_payload, settings=..., repo=..., client=..., budget=..., job_id=...)`.
  (These two functions are written by Q2 with exactly these keyword arguments; until Q2 merges, your tests monkeypatch them.)
- `BudgetExceeded` → job `over_budget`; `LLMError` or any other exception → `failed` with the message (no automatic retry).
- If `settings.enabled` is false the worker does not start.

## `app.py` (contract `contracts/llm.yaml`)
- Startup: `config.load()`, `reset_stuck()`, start the worker in a daemon thread (only when enabled).
- `POST /jobs/card-pass`: disabled → 202 `AIStatus{state:"off", message:"No AI key is set. Add LLM_API_KEY to .env to switch the AI on."}`.
  Otherwise compute status (below); if every card already has a current result → `ready` without queuing; else enqueue and
  return the status (`queued`).
- `GET /status/{v}`: `cards_total` = len(oracle_ids of the latest card_pass job for v, or 0); `cards_done` = how many of
  them have a current result (prompt version + matching text hash); `state` from the latest job (`queued`, `running`,
  `failed`, `over_budget`; `done` → `ready`). Disabled → always `off`. Enabled with no job for v → `ready` with both counts 0.
- `POST /jobs/review`: cached review (same hash, level, prompt version) → 202 with `status: ready` and its sections; disabled →
  `status: off`; summary/deep while over the matching budget → `over_budget` without queuing; else enqueue and return `queued`.
- `GET /reviews/{hash}?level=`: stored → ready with sections; else the latest review job for that hash and level → its state; none → 404.
- `POST /cards/ai`: stored current results for the ids (`result` jsonb as `CardAITags`).
- `GET /usage`: `{enabled, month, spent_usd, cap_usd, calls, models}`.
- Errors always `{"error": {"code", "message"}}` (add handlers for HTTPException and RequestValidationError like the analysis service).

## Acceptance

```
bash scripts/test-db.sh mtg_test_llm
docker compose run --rm --no-deps -e TEST_DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_llm -e DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_llm -e LLM_API_KEY=test-key -e LLM_BASE_URL=http://fake llm pytest -q llm/tests/test_client.py llm/tests/test_budget.py llm/tests/test_store.py llm/tests/test_worker.py llm/tests/test_app.py
```

No real AI calls: client tests use `httpx.MockTransport`. Required tests:
- client: strict-schema request body is exactly as above; 429 then 200 retries and succeeds; a 400 mentioning `response_format`
  falls back to `json_object` with the schema in the system prompt; fenced JSON is parsed; invalid JSON → `LLMError`; the key is not in the error text.
- budget: cost maths for gpt-6-luna (1,000,000 input with 200,000 cached and 100,000 output = $0.132); unknown model uses `unknown`;
  `check("deep")` raises at 80 % of the cap, `check("card")` only at 100 %.
- store: enqueue/claim/finish; two claims never return the same job; `reset_stuck`; card result upsert and `current_card_results`.
- worker: card_pass success posts ai-ready to a stub; `BudgetExceeded` → `over_budget`; `LLMError` → `failed`.
- app: disabled key → card-pass `off` and review `off`; enabled → `queued`; review cache hit → `ready` without a new job; `/usage` shape;
  every response validates against the generated models in `mtg_common.llm_models`.
