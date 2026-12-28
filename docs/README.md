# Docs index

Project docs for MTG Deck Visualiser. Documents that began life as Claude artifacts were copied here on 2026-12-21 when the project moved to Claude Code. The original artifacts still exist; the copies here are the ones to maintain.

## Current

| Doc | What it covers |
|---|---|
| [developer-guide.md](developer-guide.md) | How to build, run and test the app |
| [tech-design.md](tech-design.md) | Architecture and technical design |
| [code-review.md](code-review.md) | Code and architecture review (2026-12-18) |
| [keyword-list.md](keyword-list.md) | The approved keyword list and relations |
| [analysis-engine.md](analysis-engine.md) | How the analysis engine works: tags, synergy, themes, creature types, AI-made keywords, health, bracket, power (as of 2026-12-21, after MVP3) |
| [deck-types.md](deck-types.md) | Built deck types and the keyword-to-theme scoring (payoff 3, enabler 2, type only 1, self-payoff 0.25) |
| [pair-strength-plan.md](pair-strength-plan.md) | Design of the 0-100 pair synergy strength score (built in MVP3 F1) |
| [mvp3-post-mortem.md](mvp3-post-mortem.md) | What MVP3 built, what went well and badly, open loose ends, lessons for MVP4 |
| [mvp3-mvp4-plan.md](mvp3-mvp4-plan.md) | MVP3 and MVP4 plan. Both are done; MVP4 was built from the two plans below. Also holds the plan for MVP5 (login with Ory Kratos) |
| [mvp4-plan.md](mvp4-plan.md) | MVP4 card suggestions: the Engine suggestions, cut list and AI explanations, the trial results and the build order. All built and live |
| [mvp4-chat-plan.md](mvp4-chat-plan.md) | MVP4 step 6, the chat: agent harness, tools, SDK comparison, limits and build order. Agreed; 6.1 to 6.6 done and checked with the real AI, live since Dec 27, 2026 |
| [mvp4-chat-design.md](mvp4-chat-design.md) | Technical design of the chat agent inside ai-gateway-service. Agreed, built and live |
| [mvp4-post-mortem.md](mvp4-post-mortem.md) | What MVP4 built, what went well and badly, open loose ends, lessons for MVP5 |
| [balance-view-plan.md](balance-view-plan.md) | Build plan for the Balance view on Synergy: enablers and payoffs per theme, cards to add for both sides. Built and live since Dec 27, 2026 |
| [mockups/balance/](mockups/balance/index.html) | Mockup of a Balance view for Synergy, with two real decks (opens in a browser) |
| [mvp5-dev-split-plan.md](mvp5-dev-split-plan.md) | MVP5 step 5.1: a dev copy of the app with its own database server, apart from live. Plan, not built |
| [mockups/chat/](mockups/chat/index.html) | Mockup of the Chat tab on every deck, in six situations (opens in a browser) |
| [mockups/v5/](mockups/v5/README.md) | Latest UI mockups (v5), including the MVP4 Suggestions and Chat screens |
| [experiments-3d/](experiments-3d/) | Three standalone 3D UI experiments (open the .html files in a browser) |
| [reference/](reference/) | Sample data (Archidekt deck JSON, Spellbook variant) |

Donovan's take on the 3D experiments: Skyline suits an AI-overview summary page; Constellation suits synergy mapping and grading synergy tightness; Card Table is interesting but tiring to use.

## Archive (superseded or completed)

| Doc | Why archived |
|---|---|
| [archive/analysis-engine-review.md](archive/analysis-engine-review.md) | Review-only prep for MVP3; its items were implemented or dropped |
| [archive/mvp3-breakdown.md](archive/mvp3-breakdown.md) | MVP3 task breakdown; MVP3 is complete (F4 dropped, F5 command built) |
| [archive/ui-ux-review.md](archive/ui-ux-review.md) | UI/UX review of 2026-12-13; fixes went into the v5 UI (screenshots not exported) |
| [archive/technical-requirements.md](archive/technical-requirements.md) | Original requirements (2026-10-03); the stack changed (Go API, microservices) |
| [archive/backend-plan.md](archive/backend-plan.md) | Original backend plan (2026-12-10); see tech-design.md for the current layout |
| archive/ (older) | Earlier briefs, MVP1 build plan, old mockups, screenshots, ingest script |

Not copied: the first mockup canvas (UI fixes, MVP3 and MVP4, superseded by v5 on the main canvas), and the HTML version of the post-mortem (the Markdown copy replaces it).

## Original artifact links

Still live on claude.ai, for anything that did not export well (pictures, interactive mockups):

- Mockups canvas (all versions v1-v5): https://claude.ai/artifact/XhLhgeTHRxSCpebTUQrRzJ
- UI/UX review with screenshots: https://claude.ai/artifact/2dYWkm39xGSqpbFgVuAkfH
- Card Table: https://claude.ai/artifact/RYasSAysxduVvYqTrvXQNb
- Constellation: https://claude.ai/artifact/XYnVWNbvJ63ARc3DBYFNZp
- Skyline: https://claude.ai/artifact/QJ14xJyP1wuocY5RsG4KGB
