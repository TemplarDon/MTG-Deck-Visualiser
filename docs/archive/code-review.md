# Code review

> **History.** Findings 1 to 7 are fixed. What is still open is in the [developer guide](../developer-guide.md), section 9.

Reviewed on 2026-12-13 against `main` after the move to `services/` (commit aec5382). Scope: correctness, security, maintainability and test gaps.

> **Status 2026-12-19:** finding 2 is fixed (pair strength with enabler/payoff direction) and deck deletion now purges analysis and AI rows. Findings 1, 3, 4, 6 and 7 were fixed in the MVP3 foundations work. Finding 5 is still open; 8 and 9 were not re-checked. See the table in [developer-guide.md](../developer-guide.md) section 9.


## Summary

The codebase is in good shape for its size. Contracts drive the code, each service has its own database role, card data is staged and validated before it replaces live data, and AI answers are checked against a strict schema. The main problems are about **results going stale without anyone noticing**, which matters now because MVP3 is mostly tuning those results.

| # | Priority | Finding | Effort |
| --- | --- | --- | --- |
| 1 | High | Changing power weights, AI tags or settings does not refresh stored analyses | Small |
| 2 | High | Synergy ignores which side enables and which pays off, and all links count the same | Medium |
| 3 | High | A page on another website can call the local API (no origin or host check) | Small |
| 4 | Medium | Failed or lost AI jobs are never retried | Small |
| 5 | Medium | Import and reimport can duplicate decks, dead-end, or forget your choices | Medium |
| 6 | Medium | Power and health checks depend on hard-coded keyword ids | Small |
| 7 | Medium | No backups of your decks | Small |
| 8 | Low | The deck list makes one analysis call per deck, one after another | Small |
| 9 | Low | Errors are hard to trace across services | Small |

## High

### 1. Stored analyses go stale

An analysis is treated as current when its `rules_version` matches, and that version is a hash of `keywords.yaml` alone (`services/deck-analysis-service/analysis/rules.py:75`, checked in `analysis/app.py:104`). Nothing else invalidates it:

- **Power weights.** Edit `config/rules/power-weights.yaml` and every saved deck keeps its old score.
- **AI card checks.** The only trigger is the `ai-ready` call from the AI gateway, which is sent once and never retried (`services/ai-gateway-service/llm/worker.py:85`). If the hub is restarting at that moment, AI tags never appear on that deck.
- **Settings.** `PutSettings` saves the extra turn threshold without re-analysing (`services/hub-api-server/api/system.go:212`). The web app does not call it yet, so this is latent.
- **Focus view.** `get_focus` does not check the version at all (`analysis/app.py:110`), so it can show older links than the deck page.

**Fix:** make one analysis version out of the keyword rules, power weights, card prompt version, settings and a constant you bump when scoring code changes. Check it on every read, including Focus. Store which cards had AI results, so a late AI answer is picked up on the next read without the callback.

### 2. Synergy links are all equal and undirected

`edges()` links two cards when one holds keyword `a` and the other keyword `b` (`analysis/synergy.py:32`). It never looks at the enabler or payoff role, so two sac outlets can count as synergy with each other through a keyword pair. The score is the number of linked cards relative to the busiest card (`synergy.py:65`), so one broad keyword can dominate a deck.

This is the current design rather than a slip, but MVP3 pair strength builds directly on it. See the tech design, section 3.1.

### 3. Cross-site requests reach the API

There is no login, which is reasonable for a personal app bound to `127.0.0.1`. The gap is that your browser can be used against it. Checked against the running stack:

- A POST with `Content-Type: text/plain` carrying JSON is accepted through the web app. Browsers send this cross-site without asking first, so any page you visit could start an AI deep review (which costs money once per deck) or a card data refresh.
- A request with `Host: evil.example` is answered normally, which allows DNS rebinding. That would let a remote page also **read** your decks.
- `/api/v1/internal/ai-ready` is reachable through the web app's proxy.

**Fix:** in the hub, require `Content-Type: application/json` on writes and reject unknown `Host` values. In `next.config.ts`, proxy only public paths, not `/api/v1/internal/*`.

Related: Postgres is published on `127.0.0.1:5432` with default passwords. Set your own in `.env` before the first run, because role passwords are fixed when first migrated, or stop publishing the port.

## Medium

### 4. AI jobs have no retry

A failed job stays failed. `attempts` is counted but never limited or used (`llm/store.py:164`). Jobs stuck in `running` are only reset at startup (`store.py:210`), so a job that crashes the process is retried on every restart. Duplicate jobs can queue (`llm/app.py:111` and `:136`); they cost nothing when the first one succeeded, because the job checks for stored results, but repeat the spend when it failed.

**Fix:** retry a failed job a few times with a delay, cap `attempts`, and skip queueing when the same job is already queued or running.

### 5. Import edge cases

- Nothing makes `(source_site, source_deck_id)` unique, and `AnswerImport` takes no lock (`hub-api-server/api/imports.go:562`), so importing a deck twice or double-submitting creates duplicates.
- Reimport stops with "needs your input" and offers no way to answer (`api/decks.go:392`). It also re-resolves from scratch, so earlier picks and a chosen commander are lost.
- `setCommanders` adds commanders but never moves the previous one back (`imports.go:664`).
- The importer reads the whole response with no size limit (`services/deck-import-service/importer/fetch.go:67`).

**Fix:** store the user's choices per deck and apply them on reimport, route an incomplete reimport into the same choices screen as import, and lock the import row while answering.

### 6. Hard-coded keyword ids

`power.py:72-120` and `deck.py:104` look up `ramp`, `tutor`, `draw`, `removal`, `wipe` and `recursion` by name. Renaming one in `keywords.yaml` silently scores it as zero. **Fix:** fail at startup when a required id is missing, or move the mapping into the rules file.

### 7. No backups

Your decks, intent answers and AI results live only in the `pgdata` Docker volume. `docker compose down -v` or a Docker reset loses them. A nightly `pg_dump` of the `app` and `llm` schemas is enough; card data can be downloaded again.

## Low

**8. Deck list speed.** `summarise` asks for each deck's analysis in turn (`api/decks.go:131`). It is fast with a few decks (about 0.1 s for four) and grows linearly. A batch endpoint or parallel calls would fix it.

**9. Tracing and errors.**

- The request id is created per Go service and not forwarded downstream, and the Python services log with `print` or without it.
- The importer turns unexpected errors into "Something went wrong" without logging them (`importer/server.go:31`).
- The web client calls `JSON.parse` on any body, so a non-JSON error page shows a parse error instead of the real one (`services/web-app/src/api/client.ts:70`).

**Smaller items**

- The system status and error messages still use the short names `analysis`, `carddb`, `importer` and `ingest`.
- `networkx` is listed but unused; `pytest` ships in the runtime images; Python containers run as root.
- The card pass discards a card's whole answer if `remove` names one unexpected keyword (`llm/card_pass.py`).
- If a card id disappears from Scryfall data, analysis rejects the deck and the hub returns a 500, leaving the deck page unreachable. Plausible but unlikely; not reproduced.
- Deleting a deck leaves its rows in `analysis.deck_analysis` and `llm.jobs`.
- `docs/archive/backend-plan.md` describes a Go worker, live updates and a cost cap that were not built, and the README still says MVP1 is being built.

## Test gaps

| Area | State |
| --- | --- |
| Go | 84% hub, 82% cards database, 88% importer. Most hub and card tests **skip silently** without `TEST_DATABASE_URL`, so a plain `go test` passes while testing little. |
| Python | 253 of 254 pass. `test_load_cards_includes_baseline_tags` fails in a full run and passes alone, so tests share database state. |
| Web | 52 browser tests against mock data, type check and lint pass. |
| Missing | No end-to-end test across real services in the normal run; nothing covers stale analysis (finding 1), a lost `ai-ready`, reimport needing input, or concurrent imports. |
| Automation | No single command runs everything, and there is no CI. A `scripts/test-all` script would be the cheapest improvement. |

## Method

Read the service code, contracts and migrations; ran `go vet`, the Go and Python tests against a scratch database, the web type check, lint and browser tests; and sent harmless requests to the running stack (nonexistent ids only). Findings 4 to 9 come from reading the code and were not reproduced.
