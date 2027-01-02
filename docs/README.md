# Docs index

Project docs for MTG Deck Visualiser. Documents that began life as Claude artifacts were copied here on 2026-12-21 when the project moved to Claude Code. The original artifacts still exist; the copies here are the ones to maintain.

**Where a document goes:** in `docs/` if it says how the app works now or what comes next. Once a plan is built, move what is still true into an instructions doc and the plan itself into `archive/`.

## Instructions: how it works now

| Doc | What it covers |
|---|---|
| [developer-guide.md](developer-guide.md) | Start here: how to build, run, test and change the app, and its known gaps |
| [tech-design.md](tech-design.md) | Architecture (section 1). The rest is the original proposals, kept as history |
| [analysis-engine.md](analysis-engine.md) | How the analysis engine works: tags, synergy, themes, creature types, AI-made keywords, health, bracket, power, and suggestions, cuts and Balance |
| [chat-design.md](chat-design.md) | How the deck chat works inside `ai-gateway-service` |
| [deck-types.md](deck-types.md) | Deck types and the keyword-to-theme scoring |
| [keyword-list.md](keyword-list.md) | The approved keyword list and relations |

## Upcoming work

| Doc | What it covers |
|---|---|
| [mvp5-plan.md](mvp5-plan.md) | MVP5: a dev copy apart from live, then invite-only accounts with Ory Kratos. Not built |
| [mvp5-dev-split-plan.md](mvp5-dev-split-plan.md) | Step 5.1 in detail: the dev copy |
| [azure-deploy-plan.md](azure-deploy-plan.md) | Option 1 for moving live: one Azure VM, with images built by GitHub Actions into ACR. After 5.1. Not built |
| [railway-deploy-plan.md](railway-deploy-plan.md) | Option 2 for moving live: Railway, built from the repo. Has the Azure or Railway comparison. After 5.1. Not built |
| [constellate-build-plan.md](constellate-build-plan.md) | How the Commander Constellate astral theme is built, in 10 steps. Step 1 (name, mark, Nunito, palette) built |
| [ui-theme-review.md](ui-theme-review.md) | Theme, UX and layout review (Jan 2, 2027), and the direction chosen: rename to Commander Constellate, with an astral theme, the Five colours mark, Nunito and night-indigo colours. Not built |

## Mockups, experiments and samples

| Folder | What it holds |
|---|---|
| [mockups/theme-review/](mockups/theme-review/README.md) | Latest mockups: v6 (the app now, next to the proposed fixes) and v7 (Commander Constellate, astral: brand board, icon options, Deck, My decks, Synergy). They render on the canvas |
| [mockups/v5/](mockups/v5/README.md) | UI mockups (v5), including the Suggestions and Chat screens. This is what is built now |
| [mockups/balance/](mockups/balance/index.html) | Mockup of the Balance view, with two real decks (opens in a browser) |
| [mockups/chat/](mockups/chat/index.html) | Mockup of the Chat tab, in six situations (opens in a browser) |
| [experiments-3d/](experiments-3d/) | Three standalone 3D UI experiments (open the .html files in a browser) |
| [reference/](reference/) | Sample data (Archidekt deck JSON, Spellbook variant) |

Donovan's take on the 3D experiments: Skyline suits an AI-overview summary page; Constellation suits synergy mapping and grading synergy tightness; Card Table is interesting but tiring to use.

## History: what was decided and why

| Doc | What it is |
|---|---|
| [archive/chat-card-tools-post-mortem.md](archive/chat-card-tools-post-mortem.md) | The chat's card tools: trial results, what went well and badly, and the items left open when it was closed (Jan 2, 2027) |
| [archive/chat-workflow-tools-plan.md](archive/chat-workflow-tools-plan.md) | Chat workflow tools: `find_cards`, `find_similar`, job counts in `get_suggestions`, a smaller prompt. Built and deployed, except the before and after line by code |
| [archive/chat-card-search-plan.md](archive/chat-card-search-plan.md) | Chat cards only from searches: oracle tag search, `find_tags`, and where each card came from. Built and deployed |
| [archive/mvp4-post-mortem.md](archive/mvp4-post-mortem.md) | What MVP4 built, what went well and badly, lessons for MVP5 |
| [archive/mvp4-plan.md](archive/mvp4-plan.md) | MVP4 card suggestions, cut list and AI explanations. Built |
| [archive/mvp4-chat-plan.md](archive/mvp4-chat-plan.md) | The chat: why it works this way, SDK comparison, trial results. Built, except word by word answers |
| [archive/balance-view-plan.md](archive/balance-view-plan.md) | The Balance view on Synergy. Built |
| [archive/mvp3-post-mortem.md](archive/mvp3-post-mortem.md) | What MVP3 built, what went well and badly, lessons for MVP4 |
| [archive/mvp3-mvp4-plan.md](archive/mvp3-mvp4-plan.md) | First outline of MVP3 and MVP4. Done |
| [archive/pair-strength-plan.md](archive/pair-strength-plan.md) | Design of the 0-100 pair strength score. Built in MVP3 |
| [archive/code-review.md](archive/code-review.md) | Code review of 2026-12-13. What is still open moved to the developer guide |
| [archive/analysis-engine-review.md](archive/analysis-engine-review.md) | Review-only prep for MVP3; its items were implemented or dropped |
| [archive/mvp3-breakdown.md](archive/mvp3-breakdown.md) | MVP3 task breakdown; MVP3 is complete (F4 dropped, F5 command built) |
| [archive/ui-ux-review.md](archive/ui-ux-review.md) | UI/UX review of 2026-12-13; fixes went into the v5 UI (screenshots not exported) |
| [archive/technical-requirements.md](archive/technical-requirements.md) | Original requirements (2026-10-03); the stack changed (Go API, microservices) |
| [archive/backend-plan.md](archive/backend-plan.md) | Original backend plan (2026-12-10); see tech-design.md for the current layout |
| archive/ (older) | Earlier briefs, MVP1 build plan, old mockups, screenshots, ingest script |

Not copied: the first mockup canvas (UI fixes, MVP3 and MVP4, superseded by v5 on the main canvas), and the HTML version of the post-mortem (the Markdown copy replaces it).

## Original artifact links

Still live on claude.ai, for anything that did not export well (pictures, interactive mockups):

- Mockups canvas (all versions v1-v7): https://claude.ai/artifact/XhLhgeTHRxSCpebTUQrRzJ
- UI/UX review with screenshots: https://claude.ai/artifact/2dYWkm39xGSqpbFgVuAkfH
- Card Table: https://claude.ai/artifact/RYasSAysxduVvYqTrvXQNb
- Constellation: https://claude.ai/artifact/XYnVWNbvJ63ARc3DBYFNZp
- Skyline: https://claude.ai/artifact/QJ14xJyP1wuocY5RsG4KGB
