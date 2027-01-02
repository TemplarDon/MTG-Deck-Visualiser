# Developer guide

For whoever works on this codebase next. Updated 2026-12-30. Known problems are in section 9. For the architecture see [tech-design.md](tech-design.md), for the scoring [analysis-engine.md](analysis-engine.md), and for the chat [chat-design.md](chat-design.md).

## 1. The system in one picture

```mermaid
flowchart LR
  B[Browser] --> W[web-app :3000<br/>Next.js]
  W -- /api/* rewrite --> H[hub-api-server :8000<br/>Go]
  H --> I[deck-import-service :8003<br/>Go]
  H --> C[cards-database :8002<br/>Go]
  H --> A[deck-analysis-service :8004<br/>Python/FastAPI]
  H --> G[card-data-ingest-service :8001<br/>Python]
  H --> L[ai-gateway-service :8005<br/>Python]
  L -- POST /internal/ai-ready --> H
  L -- deck chat --> A
  G -- rebuild tags --> A
  I --> AR[Archidekt]
  G --> SF[Scryfall + Commander Spellbook]
  L --> LLM[OpenAI-compatible LLM]
  C & A & G & H & L & I --> DB[(Postgres :5432)]
```

Rules of the house:

- **The web app only talks to the hub.** The browser calls `/api/...` on port 3000; `services/web-app/next.config.ts` rewrites that to the hub. Nothing else is published (all ports bind to 127.0.0.1). Card pictures go through `/card-images/...` in the web app, which keeps a copy of every picture seen (volume `card-images`); the page loads the ones it lacks from Scryfall itself; pages pick them with `components/ui/cardImage.ts`, never from `image_uris` directly. An optional Cloudflare Tunnel can put the web app on a subdomain (section 6).
- **Contracts first.** Every service has an OpenAPI file in `contracts/`. Go clients/servers, Python Pydantic models and the web app's TypeScript types are generated from them (`scripts/gen.sh`). Change the contract, regenerate, then change the code.
- **One Postgres, one schema and role per service** (`card`, `ingest`, `importer`, `analysis`, `app`, `llm`). Schemas are created by `db/migrations/*.sql` (goose), run by the `migrate` container before anything else starts. Roles and their grants are in `00001` and `00006`.
- **Rules are data.** Keywords, synergy pairs, bracket signals, power weights and limits live in `config/rules/*.yaml`, built into the images of the services that read them.

## 2. Services

| Folder | Lang | Port | What it does | Start reading at |
| --- | --- | --- | --- | --- |
| `services/hub-api-server` | Go | 8000 | The public REST API. Owns the `app` schema (decks, versions, imports, intent, settings). Orchestrates every other service. | `api/decks.go`, `api/imports.go`, `api/ai.go`, `api/store.go` |
| `services/cards-database` | Go | 8002 | Read-only card lookup, name resolution (name + set/number → oracle id), combo matching, data version. | `carddb/resolve.go`, `carddb/store.go` |
| `services/deck-import-service` | Go | 8003 | Turns a deck link or a pasted list into a normalised deck. Links are Archidekt only. | `importer/urls.go` (site detection), `importer/archidekt.go`, `importer/text.go` (pasted lists and CSV) |
| `services/card-data-ingest-service` | Python | 8001 | Downloads Scryfall bulk files, Oracle Tags and Commander Spellbook variants, loads them into `card.*`, then asks analysis to rebuild tags. Weekly schedule (Mon 04:00, `TZ`) plus catch-up at start. | `ingest/runner.py`, `ingest/loader.py`, `ingest/scheduler.py` |
| `services/deck-analysis-service` | Python | 8004 | All the rule-based maths: tags, synergy, strength, themes, health, bracket, power. Stores results in `analysis.deck_analysis`. | `analysis/service.py` (the pipeline) |
| `services/ai-gateway-service` | Python | 8005 | Job queue + worker for the LLM: card checks, summary and deep reviews. Stores results in `llm.*`. | `llm/app.py`, `llm/worker.py`, `llm/card_pass.py`, `llm/prompts.py` |
| `services/web-app` | TS | 3000 | Next.js 16 / React 19 UI. | see section 5 |

Shared code: `libs/go-platform` (logger, pool, server, env helpers), `libs/go-contracts/*` (generated, do not edit), `libs/python-common/mtg_common` (DB connect + generated models).

## 3. Data flow: link to screen

1. **Import.** Web posts a link, or a pasted or chosen decklist, to `POST /imports`. The hub (`api/imports.go`) asks the import service to fetch and normalise the deck, then asks cards-database to resolve each name to an oracle id. If anything is ambiguous (name clash, no commander, unknown card) the import stays `needs_input` and the web shows the choices panel; answers go to `POST /imports/{id}/answers`. Unfinished imports are listed on My decks and can be deleted.
2. **Save.** The hub writes `app.decks` and an `app.deck_versions` row (cards + `decklist_hash`). A reimport only creates a new version when the hash changed, and keeps your earlier picks and commander; if choices are still missing it stores an unfinished import. A pasted list has no link, so it cannot be reimported.
3. **Analyse.** `hub.analyse()` (`api/decks.go`) sends the version's cards, the user's intent answers and settings to `POST /analyse` on analysis. The result is stored and returned. On every later read the hub calls `GET /analysis/{version}`; analysis answers 404 when it has none or when it is out of date, and the hub then re-runs it (the deck list and Focus do the same). It is out of date when the analysis version changed (a hash of `keywords.yaml`, `power-weights.yaml`, `thresholds.yaml`, `engine.yaml`, `themes.yaml`, the card prompt version and `TAGGING_VERSION` / `ANALYSIS_CODE_VERSION` in `rules.py`), when the extra turn threshold changed, or when the AI has since answered for a card that was waiting on it. **Bump the constant in `rules.py` when you change analysis or tagging code.**
4. **AI card check** (optional). After saving, the hub calls `queueCardPass` → ai-gateway `/jobs/card-pass`. The worker checks each card's tags against the 70 keywords using the cheap model, escalates doubtful ones, stores results in `llm.card_results`. When done it POSTs `/api/v1/internal/ai-ready` to the hub, which re-analyses (analysis now merges the AI tags) and queues the summary review.
**Deck notes.** After the summary review, ai-gateway queues a `deck_notes` job (`llm/deck_notes.py`): the cheap card model writes one note per card in this decklist from the card pass's general note, the decklist, the summary and the card's top partners. `GET /decks/{id}/notes` returns them and queues any that are missing or out of date. Stored in `llm.deck_notes` by decklist hash.

**Suggestion explanations.** `POST /decks/{id}/suggestions/reasons` queues a `suggestion_reason` job (`llm/reasons.py`) for one card on the deck's suggestions, up to a daily limit in `llm.yaml`. `GET` only reads. Stored in `llm.suggestion_reasons` by decklist hash. How suggestions work: [analysis-engine.md](analysis-engine.md), Suggestions, cuts and Balance.

5. **Show.** `GET /decks/{id}` returns `DeckDetail` (deck + full analysis + AI status). The web app derives everything on screen from that one payload. Focus graphs come from `GET /decks/{id}/synergy/focus`; card insight from `GET /decks/{id}/cards/{oracle_id}`; the Balance tab from `GET /decks/{id}/balance` (counts, quick) and `/balance/cards` (cards to add, a few seconds).

## 4. Where the key logic lives

All of this is in `services/deck-analysis-service/analysis/` and is **pure Python** (no HTTP, no DB) except `service.py`, `cards.py`, `tagging.py` (DB access) and `app.py` (HTTP).

| Topic | File | Notes |
| --- | --- | --- |
| Pipeline | `service.py` `analyse()` | load cards → combos → edges → strength → link counts/scores → bracket → power → stats/themes/health → store. Read this first. |
| Rules loading | `rules.py` | Parses the rules files. `Rules.version` (tagging) hashes `keywords.yaml` and `TAGGING_VERSION`; `analysis_version()` covers everything a stored result depends on. `check_required()` stops startup if a keyword id the code needs is missing. Files are read once per process. |
| Baseline tagging | `tagging.py` `tag_card()` | Per keyword: regex on Oracle text (card name replaced by `~`), Scryfall Oracle Tag slugs, and type-line words. Each match is a tag with role `enabler`/`payoff` and source `regex`/`oracle_tag`/`type`. `rebuild()` writes `analysis.card_mechanics` for all cards; `ensure_tags()` rebuilds when the rules version changes. |
| AI tags | `ai_tags.py`, `cards.py` | Effective tags = baseline − AI removals + AI additions (read from `llm.card_results`). Oracle Tag tags are never removed. AI tags carry a `reason`. |
| Synergy edges | `synergy.py` `edges()` | Two non-land deck cards link when one has keyword *a* and the other *b* for a relation in `keywords.yaml`. One edge per keyword pair. |
| Pair strength | `strength.py` `annotate()` | Link value = relation weight/3 × role fit (1.0 enabler↔payoff, else 0.6) × engine factor of both cards (1.0 / 0.35) × average cost factor. A pair's links stack (v1 + v2/2 + v3/4…) and map to 1–90 via `90·(1−e^(−1.6x))`. Pairs inside a matched Spellbook combo are 100. Also sets edge `direction` (enabler→payoff) and `combo`. |
| Engine check | `strength.py` `engine_check()` | Follows `engine.yaml`: card type, then Oracle Tags, then rules text lines. Returns the reason and what matched; Card insight shows it. Each edge also carries a `breakdown` of its strength. |
| Card score | `synergy.py` `scores()` | Sum of a card's 5 strongest partner strengths, normalised to 0–100 against the best card. Falls back to link counts for old stored results with no strengths. |
| Balance | `balance.py` | Enabler and payoff cards for each payoff keyword of the main themes, and cards to add to either side. Counts only, no judgement. Shares the pairing and ranking of `suggest.py`; worked out on request, never stored. |
| Keyword counts, focus | `synergy.py` `keyword_map()`, `focus()` | `keyword_map` counts holders per keyword and linked pairs per relation, for the Graph lab, the page header and the chat (its own tab was replaced by Balance). Focus is the 1- or 2-ring neighbourhood of one card, computed from the *stored* edges. |
| Themes | `themes.py` | An `engine: true` keyword with ≥3 holders is a theme; core = only that engine keyword, bridge = several; gaps = partner keywords with <3 cards. |
| Health, stats | `deck.py` | Card/land counts, colour identity, ramp, draw and removal minimums (`thresholds.yaml`), legality; curve and pips. |
| Bracket | `bracket.py` | Official Commander Bracket estimate from rules: Game Changers (Scryfall flag, with limits and the fast mana list in `thresholds.yaml`, per Wizards' 14 December 2026 update), mass land denial, extra turns (threshold in settings), tutors/combos from Spellbook, plus the user's intent. Gives per-rule status and per-card badges. Signals are defined in `keywords.yaml` under `bracket_signals`. |
| Power | `power.py` | Six sub-scores (speed, consistency, interaction, win power, mana base, resilience) → weighted average using `power-weights.yaml` → clamped to the bracket's band. It looks up `ramp`, `tutor`, `draw`, `removal`, `wipe`, `recursion` **by keyword id**, so the service refuses to start if one is renamed. |
| LLM gateway | `ai-gateway-service/llm/` | `config.py` (env only, no defaults), `client.py` (OpenAI-compatible HTTP), `prompts.py`, `card_pass.py`, `review.py`, `worker.py` (polls `llm.jobs`), `store.py` (repo), `usage.py` (token log). |

Local API protection: `hub-api-server/api/guard.go` accepts only local `Host` names plus the optional `PUBLIC_HOSTNAME`, refuses foreign `Origin`s and requires JSON on writes; `web-app/src/proxy.ts` does the same host check and blocks `/api/v1/internal*`. Failed AI jobs are retried up to 3 times (`llm/store.py`, `llm/worker.py`).

Hub-side extras: `api/insight.go` builds Card insight (partners from edges, combos, bracket notes, AI tags); `api/system.go` has system status, import sources, ingest trigger and settings.

## 5. Web app (`services/web-app`)

Next.js App Router, CSS modules, `@xyflow/react` (React Flow) for graphs, `d3-force` physics, `motion` for animation, `react-force-graph-2d` for the Graph lab. Package manager pnpm, Node 24 (pinned in `package.json`).

Routes (`src/app`): `/` My decks, `/import`, `/decks/[id]` Deck overview, `/decks/[id]/suggestions` (cards to add, cards to cut and a trial list; no AI), `/decks/[id]/chat` (conversations with the AI about the deck), `/decks/[id]/synergy` (tabs by `?view=balance|themes|focus|lab&kw=&card=`), `/decks/[id]/cards/[oracleId]` Card insight. Pages are thin; the code is in `src/components/`:

- `deck/`: `model.ts` (pure grouping and sums, every number on the page is computed here), `CardStacks.tsx` (piled stacks, commander section, maybeboard section), `SummaryTiles`, `BracketPanel`, `PowerPanel`, `HealthChecks`, `AIReview`, `useDeckView` (list/cards, S/M/L, stored locally).
- `chat/`: `ChatPage` (layout, message box), `useChat` (asks for news every second while a question is in progress), `Message`, `ChatSide` (What if, memory), `words.ts` (steps and starter questions in plain words). Shares `useTrial` and `Measures` with `suggestions/`.
- `synergy/`: `SynergyPage` (tabs + context bar), `FocusView` + `focus/`, `ThemesView` + `themes/`, `BalanceView` (first tab; shares the trial list in `suggestions/useTrial.ts`), `lab/` (experimental force graph), `strength.ts` (strength → line width/opacity), `model.ts` (derived lookups), `query.ts` (URL state).
- `graph/`: shared canvas, `useForcePhysics` (d3-force), camera ease, ripple.
- `import/`, `home/`, `insight/`, `ui/` (shared: `TiltCard` hover tilt, `CardPreview` full-card popup driven by `cardRegistry`, `KeywordInfo`, `index.tsx` helpers like `useAsync`).
- `api/client.ts`: typed client over `api/schema.d.ts` (generated, never hand-edit). `AppHeader` is the top bar with the deck switcher and commander colours.

**Tests.** `pnpm test:e2e` runs Playwright against `next dev` on :3100 and a mock API (`mock/server.mjs`, :8100). `tests-live/` holds a real-stack e2e config and screenshot scripts. `pnpm typecheck` and `pnpm lint` also exist. When you add an API field, add it to the mock server too or the tests will not see it.

## 6. Run, test, rebuild

```bash
cp .env.example .env              # first time; AI vars optional (see section 7)
docker compose up -d --build      # everything; open http://localhost:3000
docker compose logs -f hub-api-server
```

**Live and dev.** The running app uses only what is built into its images, so nothing in this folder reaches it until you deploy with `--build`. Always deploy with `--build`. Tests and scripts add `docker-compose.dev.yml`, which links the Python code, rules and fixtures of this folder into separate `mtg-deck-visualiser-dev-*` images. Never use that file with `up`. Both use one database server: live is `mtg`, tests use `mtg_test_*`.

**What a change needs** (project rule: after every change, rebuild/relaunch and check at http://localhost:3000):

| You changed | Do |
| --- | --- |
| Python service code (`analysis/`, `llm/`, `ingest/`) | `docker compose up -d --build <service>`. A restart alone changes nothing. |
| `config/rules/*.yaml` | Built in too: `docker compose up -d --build deck-analysis-service ai-gateway-service`. Stored analyses then count as stale and are recomputed on next read. |
| Go service | `docker compose up -d --build hub-api-server` (or the service name). |
| Web app | `docker compose up -d --build web-app` (the image is built, not mounted). Faster loop: `pnpm dev` in `services/web-app` with the stack running (it proxies to `127.0.0.1:8000`). |
| A contract in `contracts/` | `bash scripts/gen.sh` (needs Go, Docker, pnpm), then rebuild what changed. |
| DB schema | Add `db/migrations/0000N_*.sql` (goose), then `docker compose up -d --build migrate`. Never edit an applied migration. |

**Tests.**

- Everything: `bash scripts/test-all.sh` (needs Docker, Go and pnpm). Each suite gets a fresh test database; the live `mtg` database is not touched.
- One suite: copy its line from that script. Go tests need `TEST_DATABASE_URL` or most skip silently. `test_live_rules.py` checks the real keyword file.
- Web: see section 5.
- Refresh card data now: `docker compose run --rm card-data-ingest-service python -m ingest run` (needs internet; first run downloads ~400 MB, ~40 s).
- There is no CI yet.

**Backups.** The `backup` service dumps the `app` and `llm` schemas (your decks, answers and AI results) to `data/backups/` once a day while the stack runs. Card data is not included because it can be downloaded again. Old dumps are never deleted, so clear them out now and then. To read one back into a new database:

```bash
docker compose exec backup createdb -h db -U postgres mtg_restored
docker compose exec backup pg_restore -h db -U postgres -d mtg_restored //backups/<file>.dump
```

(`//backups` is for Git Bash; use `/backups` in PowerShell.) Restoring over the live `mtg` database has not been tried.

**Access from outside (optional).** The `cloudflared` container connects the web app to a subdomain through a Cloudflare Tunnel. It is off unless `COMPOSE_PROFILES=tunnel` is set, no inbound port is opened, and it shares a network with `web-app` only. The app has no login of its own, so set it up in this order (checked against Cloudflare's docs on 2026-12-26):

1. In Zero Trust, add **One-time PIN** as an identity provider (Integrations > Identity providers).
2. Create a **self-hosted application** (Access controls > Applications) for the subdomain, with an Allow policy listing the invited emails. Everyone else is denied.
3. Create a tunnel (Networking > Tunnels). Copy only the token from the install command; don't run the command.
4. In `.env`, set `PUBLIC_HOSTNAME` (the bare name, such as `mtg.example.com`), `TUNNEL_TOKEN` and `COMPOSE_PROFILES=tunnel`, then run `docker compose up -d --build`. `docker compose logs cloudflared` should show registered connections.
5. Only now add the tunnel's route (Routes > Add route > Published application): the subdomain, with service URL `http://web-app:3000`.
6. In a private window, check that the login page appears, that an email not on the list gets no code, and that importing a deck works.

Everyone who is let in shares the same decks and can edit or delete them, and opening or importing a deck can start paid AI calls. To turn outside access off, delete the route, then run `docker compose stop cloudflared` and blank the three settings.

## 7. Configuration

| Where | What |
| --- | --- |
| `.env` (from `.env.example`) | Postgres and per-service DB passwords, `TZ`, and the AI settings: `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_CARD_MODEL`, `LLM_ESCALATION_MODEL`, `LLM_SUMMARY_MODEL`, `LLM_DEEP_MODEL` (all required, **no defaults**; if any is empty the AI stays off and the app says which), optional `LLM_MAX_OUTPUT_TOKENS`, `LLM_REASONING_EFFORT`. Outside access (optional): `PUBLIC_HOSTNAME`, `TUNNEL_TOKEN`, `COMPOSE_PROFILES`. Any OpenAI-compatible endpoint works. |
| `config/rules/keywords.yaml` | The fixed keyword list: 70 keywords, 98 weighted relations (1–3), bracket signals. Per keyword: regex patterns per role, Oracle Tag slugs, type words, `engine` flag, info-popup texts. Header comment documents the matching order. Human-readable list: `docs/keyword-list.md`. |
| `config/rules/power-weights.yaml` | Sub-score weights, per-card inputs, bracket bands. Backend-only by design (no UI). |
| `config/rules/thresholds.yaml` | Health check minimums, land ranges, theme minimum, Game Changer and fast mana limits. |
| `config/rules/engine.yaml` | What makes a card an engine or one-shot: card types, Oracle Tags, rules text patterns. |
| `config/rules/themes.yaml` | Deck themes: which keywords add to which theme, and the points for a payoff, enabler or card type. `analysis/deck_themes.py` turns them into percentages shown on the Deck page; a card that both supplies and pays off a theme counts its lesser role at `self_payoff_share` (0.25). A relation marked `payoff_only` in `keywords.yaml` (theft) links a payoff to an enabler only. Its `typal` section sets up creature type synergy: `analysis/typal.py` makes a keyword per creature type a deck pays off (`typal-` Oracle Tags) and supplies, linking only payoff to member. |
| `config/rules/suggestions.yaml` | Engine card suggestions: what counts as a main theme, when payoffs or enablers are short, how much popularity matters, the categories (Creatures, Removal, Lands and so on), and what makes a card worth keeping. Not part of the analysis version, because suggestions are worked out on request |
| `config/rules/llm.yaml` | Card-pass batch size and prompt versions. Bump a prompt version to force cards to be re-checked. |
| `config/rules/oracle-tags.yaml` | Oracle tags about a card's printing, name or history (cycles, errata, puns, storylines), not what it does. The chat's tag lookup leaves them out and "cards like X" gives them no weight. Not part of the analysis version |
| `docker-compose.yml` | Service wiring and env. |

## 8. Where to start for common changes

- **Rule: saved decks validate, they never decide.** This covers the curated baseline in `config/rules/`. Base its keywords, payoff and enabler pairings, relations and weights on Magic rules text, Scryfall Oracle Tags and counts over all Commander-legal cards. Use saved decks only afterwards, to check that the logic works. If one looks wrong, fix the general rule, never fit it to that deck. AI-made keywords are exempt: they are made from one deck by design.
- **Add or tune a keyword / relation:** edit `keywords.yaml` (pattern, oracle tag, relation weight), rebuild analysis, check the deck. Patterns match lower-cased text with the card's own name replaced by `~`. The unit test `test_live_rules.py` guards the real file. Update `docs/keyword-list.md` and the AI's list follows automatically (`llm/keywords.py` reads the same file).
- **Change how strong a pair is:** `strength.py` constants (`LOOSE_FIT`, `ONE_SHOT_FACTOR`, `CURVE`, `cost_factor`) and `relations[].weight`. Run `test_strength.py`.
- **Improve engine detection:** edit `config/rules/engine.yaml` and rebuild analysis; the cases are in `test_engine.py` and `test_strength.py`.
- **Change the engine suggestions:** `analysis/suggest.py` (cards to add), `analysis/cuts.py` (cards to cut) and `config/rules/suggestions.yaml`, then rebuild analysis. `bash scripts/check-suggestions` prints each stored deck's gaps and categories, and how highly the ranking places the deck's own hidden cards. It is a check, not a target.
- **After a card data update, check the oracle tags:** `bash scripts/check-oracle-tags` lists tags that look like trivia and are in no list of `config/rules/oracle-tags.yaml`. Put each in `skip` or `keep`, then rebuild analysis.
- **Change the Balance tab:** `analysis/balance.py` and `BalanceView.tsx`. Both are explained in [analysis-engine.md](analysis-engine.md). Row titles and the words for each side are `gap_words` in `config/rules/suggestions.yaml`. The tab shows counts and leaves the verdict to the player, so do not add targets or "short of" labels.
- **Change bracket or power:** `bracket.py`, `bracket_signals` in `keywords.yaml`, `thresholds.yaml`, `power-weights.yaml`, `power.py`.
- **Add an API field:** edit `contracts/*.yaml` → `scripts/gen.sh` → Python/Go implementation → mock server → UI.
- **Add an import site:** new adapter in `deck-import-service/importer/` next to `archidekt.go`, register in `urls.go`; the hub lists sources via `api/system.go` `ListImportSources`.
- **Change an AI prompt or model:** `llm/prompts.py`, `llm.yaml` version, env models. Fake provider for testing: `scripts/fake_openai.py`.
- **Add a Deck/Synergy UI piece:** components under `components/deck` or `components/synergy`; keep numbers in `model.ts`; add a Playwright spec in `tests/`.
- **New table:** new migration, plus grants for the owning role in a new grants migration.

## 9. Known gaps and gotchas

Still open, from the [code review](archive/code-review.md), the post-mortems and later checks (2026-12-30):

| Area | Gap |
| --- | --- |
| Tests and live | Tests use live's database server, and `scripts/test-db.sh` can recreate its container. [MVP5 step 5.1](mvp5-dev-split-plan.md) fixes this |
| Backups | They sit on the same PC, nothing warns when one fails, a failed one leaves an empty `.part` file, and old ones are never deleted. `docker compose down -v` still deletes the live database |
| Passwords | The databases use the default passwords unless `.env` set others before the first start. The app has no login of its own |
| Tracing | Go services make a request id but don't pass it on, and the ingest service logs with `print` |
| Error pages | `web-app/src/api/client.ts` parses every reply as JSON, so another kind of error page shows a parse error |
| Status page | It doesn't check `ai-gateway-service`, and uses the short names `carddb`, `importer`, `analysis` and `ingest` |
| Deck list | One analysis call per deck, one after another. Fine with a few decks |
| Card pass | An AI answer that removes a keyword the card doesn't have is thrown away whole |
| Missing cards | If a card id leaves Scryfall's data, its deck probably can't be opened. Not reproduced |
| Python images | They run as root and include `pytest` |
| Chat | The conversation title narrows as the window does: about 100 pixels at 1,100 wide, and nothing at 1,000 (checked on the mock app, 2026-12-31). The three columns keep fixed widths. Answers don't appear word by word ([planned](archive/mvp4-chat-plan.md#improvement-resumable-streams), not built) |
| Chat cards | A card the AI remembers and then searches by name counts as found by a search, so evidence can be made up. Card-finding answers differ between repeats (trial, Jan 2, 2027). See the [post-mortem](archive/chat-card-tools-post-mortem.md#remaining-items) |
| Suggestions | A payoff tag doesn't say what it needs, so "Whenever a Dragon enters" counts for any creature |
| Tuning | The power weights are still the first defaults. Bands, targets and weights can't be changed in the app |
| To decide | Whether the GitHub repository stays public, and what the chat really costs per month (check OpenAI's usage page) |

Other things to know:

- No service follows this folder by itself. Forgetting `--build` is the usual "my change isn't showing" cause.
- `schema.d.ts`, `libs/go-contracts/*` and `mtg_common/*_models.py` are generated. Edit contracts instead.
- The Graph lab tab is experimental (its 3D mode was removed).
- Cloud sessions cannot reach Scryfall; ingest runs on your machine.
- [docs/README.md](README.md) lists every document as instructions, upcoming work or history.

## AI-made keywords

On a deck visit the AI gateway queues one `keywords` job per decklist (`llm/keyword_proposals.py`, summary model). It proposes at most three keywords the curated list misses. Code checks them (name not already used, patterns compile and are not too broad, at least one enabler and one payoff in the deck, not a near copy of an existing keyword) and stores every proposal in `llm.tag_proposals`. Accepted ones go to `llm.ai_keywords` with no approval step, apply to all decks (`analysis/ai_keywords.py`) and are labelled AI in the app. Switch one off with `UPDATE llm.ai_keywords SET enabled = false WHERE id = '...';`.

## Tuning the power weights (dry run)

Try new power weights on the saved decks without changing anything stored:

1. Copy `config/rules/power-weights.yaml` to a scratch file, for example `my-weights.yaml`, and edit the weights or inputs.
2. Run `bash scripts/tune-power my-weights.yaml out.csv`. It prints each deck's total before and after, the unclamped score, and each sub-score as `before->after`. The CSV is written to `out.csv`. Without a weights file it shows the current scores only. Nothing is stored: the run uses a read-only connection.
3. The saved decks are a check on the weights, not a target to fit. When a change is justified for Commander decks in general and the numbers hold up, copy the file over `config/rules/power-weights.yaml` to keep it. Saved decks refresh on their next read, because the weights are part of the analysis version.
