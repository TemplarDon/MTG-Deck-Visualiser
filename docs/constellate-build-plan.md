# Build plan: Commander Constellate, astral

2 January 2027. This plan builds the direction chosen in [ui-theme-review.md](ui-theme-review.md): the rename to Commander Constellate, the astral theme, the Five colours mark and Nunito. The design is on the canvas page **v7 · Commander Constellate, astral** (https://claude.ai/artifact/XhLhgeTHRxSCpebTUQrRzJ).

All of it is front end, in `services/web-app`. No API, database or Python service changes, except step 4's mana symbols, which need local copies served like `/card-images`.

## How the theme is wired now

- `src/styles/tokens.css` holds every colour, font, radius and timing. CSS modules read them with `var(--…)`. Only about 15 colours are hard-coded in CSS, most of them shadows.
- `src/app/layout.tsx` loads fonts with `next/font/google` (Space Grotesk, Plex Sans, Plex Mono) and sets the title and description.
- `src/components/AppHeader.tsx` draws the brand (two card outlines, "Deck Visualiser") and the deck bar.
- `src/app/favicon.ico` is the default favicon.
- The Synergy canvases set colours in TypeScript: `synergy/lab/Lab2D.tsx`, `synergy/lab/labGraph.ts`, `synergy/model.ts`, `graph/GraphCanvas.tsx`. They don't follow the tokens.
- `var(--accent)` is used 57 times in 19 files, for actions, selection, AI, warnings and chart bars alike.

## Steps

Each step is shippable on its own and leaves the app consistent. Effort: S is under an hour, M a few hours, L a day or more.

| # | Step | What changes | Files | Effort |
|---|---|---|---|---|
| 1 | **Name, mark, font, palette** | Title and description say Commander Constellate. The header shows the Five colours mark and the two-weight wordmark. An SVG favicon replaces `favicon.ico`. Nunito replaces Space Grotesk as `--font-display`. The existing tokens take the night-indigo values, and amber becomes starlight gold. New role tokens are added (`--ai-*`, `--data`), not used yet. Hard-coded charcoal (`#111318`) in CSS moves to tokens. | `layout.tsx`, `AppHeader.tsx`, `AppHeader.module.css`, `tokens.css`, `app/icon.svg`, a `BrandMark` component, 4 CSS files | M |
| 2 | **Colour roles (A1)** | Each `var(--accent)` use is sorted into a role: action (gold), selection (neutral raised surface or underline), AI (nebula violet), warning (flare, with a triangle), data (deck tint, step 3). After this, gold means "you can press this" and nothing else. | the 19 files that use `--accent`, `AiKeyword.module.css` | M |
| 3 | **Deck tint (A2)** | The deck layout sets `--deck-tint` from the commander's colour identity: one colour uses its mana colour, two or more a blend chosen per pair, colourless a silver. It drives the curve, synergy and balance bars, the active deck-tab underline, and a segmented stripe at the top of the deck bar. | `AppHeader.tsx` deck bar, `deck/`, `synergy/balance.module.css` | M |
| 4 | **Mana symbols (A3)** | Real mana symbol SVGs in place of the letter circles and raw `{2}{G}` text, copied locally and served from the web app. | a symbols route or `public/`, `components/ui/index.tsx`, `CardInsight.tsx`, deck bar, My decks | M |
| 5 | **Star motifs** | A static star field in the top bar and deck banner, drawn once as an SVG background (no animation, nothing on card pictures). A divider with a small gold star between page sections. | `AppHeader.module.css`, a `StarField` component, `globals.css` | S |
| 6 | **Commander banner and deck shelf (A4, B6)** | The deck page header gets the commander's `art_crop` as a darkened banner. My decks becomes a shelf: an art strip, mana symbols and small bracket and power meters on each row. | `DeckHeader.tsx`, `home/` | M |
| 7 | **Layout fixes (B1, B2, B3, B5, B7)** | Passing checks fold into one line. The repeated deck title row goes. The AI summary opens at the Game plan with "Read all". Themes shows the top 8 with "23 more". Import loses the "Coming later" pills, and the button moves under the preview. | `HealthChecks.tsx`, `DeckHeader.tsx`, `AIReview.tsx`, `themes/`, `import/` | M |
| 8 | **One segmented control (B4)** | One control for Synergy views, Suggestions, Group by and S/M/L. The underline stays for page-level tabs only. | `ui/`, `synergy/SynergyPage.tsx`, `suggestions/`, `deck/` | M |
| 9 | **Themes as a constellation** | Synergy Themes draws themes as named stars with their cards around them, and gold dashed lines for cards that bridge themes. Canvas colours come from the tokens (C3). | `synergy/themes/`, `synergy/lab/`, `synergy/model.ts` | L |
| 10 | **Type and shape tokens (C1, C2)** | Type-size tokens with a 12px floor, radii mapped onto the 3 radius tokens, and two shadow tokens. Done alongside steps 2 to 8 as each file is touched, not as a separate sweep. | all CSS modules | M |

**Order.** 1, then 2 and 3 together (both sort out what colour means), then 4, 5, 6. Steps 7 and 8 can go at any point after 2. Step 9 last: it is the largest and the one most open to change once you see the rest.

## Rules

- No stars, glows or sparkles on card pictures. Motifs live in the top bar, banners and empty space.
- No purple gradient washes across panels. The AI violet marks AI content only.
- Nunito for the wordmark, titles, section headings and deck names. Never long body text, which stays Plex Sans. Numbers stay Plex Mono.
- Keep cards high on the deck page. No step may push the card list down.
- Desktop only.
- Live changes only with `docker compose up -d --build web-app`, and only when you say so.

## Not in this plan

- **The live address.** `mtg-ai.tamagodon.com` stays. Changing it means a new Cloudflare route and Access policy.
- **The repository and folder names.** They stay `MTG-Deck-Visualiser`. Only what the user sees changes.
- **A light theme.** The app stays dark only.

## How each step is checked

`pnpm typecheck`, `pnpm lint` and `pnpm test:e2e` (mock API) must pass. Then `pnpm dev` on a spare port against the running stack, with screenshots of My decks, Import, Deck, Synergy, Suggestions and Chat at 1440×900, compared with the v7 boards.

## Progress

| Step | State |
|---|---|
| 1 | Built 2 January 2027 in 9819b6d, not deployed. Typecheck, lint and 117 e2e tests pass. Checked on `next dev` against the running stack. Until step 2, gold still marks the mana curve, selected tabs and chips. |
| 2 | Built 2 January 2027 in b92e21a, not deployed. Tokens: `--select`, `--select-bg` and `--select-text` (periwinkle) for picked options, tabs, cards and cards being tried, and the AI tokens for AI labels, AI progress, "Explain with AI" and cards named in chat answers. Bars, scores and combos use `--data`. Warnings use `--warn-*` with a ▲ mark (the stale banner, AI status, import issues, error boxes, chat notices, B4+ and Game Changer chips, "Needs you"). Gold is left on 22 uses: buttons, links, focus rings and the mark's star. `--accent-soft-text` is gone. Typecheck, lint and 117 e2e tests pass. |
| 3 | Built 2 January 2027, not committed or deployed. `components/ui/deckTint.ts` picks the tint: one colour uses its mana colour, two or more blend, with black at half weight, and colourless is silver. The deck bar sets `--data` page-wide while a deck is open, so the curve, bars, scores, pair strength and the active deck tab all follow it. The identity line is now one segment per colour, 3px. Balance pips stay neutral, because a blue tint sits too close to the periwinkle of cards being tried. |
| 4 | Built, not committed. **Changed from the plan:** the symbols are drawn in `components/ui/ManaSymbol.tsx` (sun, drop, skull, flame, tree, diamond, and numbers on the colourless disc) instead of copied from Scryfall, so they need no download, no new route and work offline and in tests. Used for colour identity everywhere (`ManaPips`) and for mana costs on the card page (`ManaCost`). Swapping in Scryfall's SVGs later only touches `ManaSymbol`. |
| 5 | Built, not committed. A `.starfield` class in `globals.css` (one SVG tile, no animation) on the top bar, the commander banner and the Themes canvas. `StarDivider` sits under the AI summary, inside the existing gap, so it adds no height. |
| 6 | Built, not committed. The deck header is a banner with the commander's `art_crop` on the right, faded to the left. My decks rows start with an art strip and have a power meter. |
| 7 | Built, not committed. B1: passing checks fold into "7 of 7 checks pass · …" with "Show all checks". B2: the deck name h1 is for screen readers only, since the deck bar shows it. B3: the AI summary shows the Game plan in full and cuts the rest to about three lines, with "Read all". B5: Themes shows the top 8 themes and "N more"; Suggestions keeps type chips and puts the jobs (Ramp, Removal and so on) in one Role menu (`tests/suggestions.spec.ts` updated to pick Removal there). B7: Import shows one line of sites, and "Visualise deck" sits under the preview. On Tasha Happy Gaming at 1440×900 the cards now start at y 1090, against 1275 on the live app. |
| 8 | Built, not committed. `--seg-*` tokens give every segmented control one look: night fill, periwinkle for the picked option. Used by Synergy views, Cards to add or cut, Group by, View, S/M/L, the side panel, Enablers or Payoffs and the Graph lab. The deck bar keeps its underline. |
| 9 | Built, not committed. Themes hubs are named stars in the theme colour on a star field. A bridge card's lines to its other themes are dashed. **Changed from the plan:** the dashed lines use the theme colours, not gold, because gold means "press this" since step 2. C3: canvas colours come from `components/graph/tokens.ts`, which reads `tokens.css` once. |
| 10 | Built, not committed. Type tokens `--text-xs` (12px) to `--text-4xl` (34px), with nothing below 12px except the decorative ▲. `--radius-xs` (4px) is added for chips; other radii map onto the existing three. `--shadow-1` and `--shadow-2` replace five hand-written shadows. |

All ten steps are live since 2 January 2027 (commits 9819b6d, b92e21a, 69cf78f). After all ten steps: typecheck, lint and 117 e2e tests pass, with no errors in the browser console on `next dev` against the running stack.

## v6 layout pass (2 January 2027)

The ten steps above missed part of the layout on the v6 boards ("Theme review: now vs proposed"). This pass builds it, in 78ab593, live since 2 January 2027.

- **Deck page, as on the v6 Deck board.** The commander hero runs the full width under the deck bar, with the kicker line ("Commander deck · … · imported from Archidekt"), the deck name as a visible 48px h1 (this reverses B2) and the tools. Bracket and Power are raised panels with a card-frame inner line. Deck synergy has a bar in the deck tint. The star divider sits under the stats. Themes and "✓ 7 of 7 checks pass · Show" share one line, and checks that need a look still show below it. The AI summary is one row: the title and model on the left, the Game plan as one paragraph with "Read all (…)" in the middle, and Hide on the right. On Counter Intelligence++ at 1440×900 the cards start at y 750, against 1090 after step 7.
- **Colour roles, as on the v6 roles board.** A picked option is raised and neutral, with a line in the deck tint underneath (`--seg-on-*`). A picked filter chip has a light border, white text and no fill (`--chip-on-*`). A picked card and cards being tried stay periwinkle. A main button that can't run yet is grey, not dim gold.
- **Deck tint, as on the v6 tint board.** One or two colours: the colour with the most pips. Three or more: a muted gold. The deck bar reads the pips from the deck page through `useRememberPips`.
- **Synergy Themes.** The theme chips fit on one row, biggest first, with "N more themes ▾". The graph starts at y 362, against 410.
- **My decks.** Shelf (new, the default) or Table, remembered on this computer. Each tile shows the commander's painting, the name, the bracket and aim, the pips, and power with a meter. The top line and the meter use the deck's own tint.
- **Import.** "Visualise deck" closes the preview box.

Typecheck, lint and 118 e2e tests pass. One test is new (the shelf). `deck-ai`, `home` and `delete` now press Read all or Table first.
