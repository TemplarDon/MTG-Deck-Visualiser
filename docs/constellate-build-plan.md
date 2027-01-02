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
| 2 | Built 2 January 2027, not committed or deployed. Tokens: `--select`, `--select-bg` and `--select-text` (periwinkle) for picked options, tabs, cards and cards being tried, and the AI tokens for AI labels, AI progress, "Explain with AI" and cards named in chat answers. Bars, scores and combos use `--data`. Warnings use `--warn-*` with a ▲ mark (the stale banner, AI status, import issues, error boxes, chat notices, B4+ and Game Changer chips, "Needs you"). Gold is left on 22 uses: buttons, links, focus rings and the mark's star. `--accent-soft-text` is gone. Typecheck, lint and 117 e2e tests pass. |
| 3 to 10 | Not started |
