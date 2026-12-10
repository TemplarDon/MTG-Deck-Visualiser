# Agent Y · web: Themes and Focus rebuilt with React Flow

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both. Two changes to WEB-COMMON for you:
the AI rule no longer applies, and you **may** use `@xyflow/react` (React Flow 13) and `motion` (Motion 14), both already installed.
React Flow 13 is newer than your training data: read `web/node_modules/@xyflow/react/dist/index.d.ts` for exact prop names
(for example dark mode is `forceColorMode="dark"`, not `colorMode`).

**Goal:** Donovan wants the Synergy sub-pages to feel alive and readable: rebuild the **Themes** and **Focus** views with React Flow,
animation, and full names (no two-letter codes as the main label; they may stay as small secondary tags).

**You own:** `web/src/components/synergy/ThemesView.tsx` and `web/src/components/synergy/FocusView.tsx` (rewrites), new files
`web/src/components/synergy/themes/**` and `web/src/components/synergy/focus/**`, and `web/tests/synergy-themes-focus.spec.ts` (new).
You may edit the Themes/Focus tests in `web/tests/synergy.spec.ts` ("card picked … opens Focus", "zero-link state", tab tests) so they
work with the new views. Do not touch KeywordMapView or `synergy/keywordmap/**` (agent X owns them), nor shared files.
`themeLayout.ts` and `layout.ts` in `synergy/` may be deleted if your new code no longer uses them (check the other views don't).

**Read first:** the current `ThemesView.tsx`, `FocusView.tsx`, `SynergyPage.tsx` (props, selection, chips, URL state to keep),
`web/src/components/graph/GraphCanvas.tsx`, `web/src/components/graph/layout.ts` (`forceLayout`, `ringPositions`),
`web/src/components/graph/graph.css`, `web/mock/data/deck-1.json` (`analysis.themes`: 16 themes; `analysis.cards`; `analysis.edges`),
and `web/mock/server.mjs` (the focus endpoint).

## Themes view
1. Above the canvas keep the theme chips row (full names + counts).
2. **Canvas** (`GraphCanvas`, 640 px desktop / 460 px mobile): one **hub node** per theme (pill with the full theme name, card count,
   keyword colour, size by `strength`), and one **card node** per card in any theme (small round avatar using the card's
   `image_uris.art_crop` when present, else a coloured dot, with the card name shown on hover/focus and when its theme is selected).
   Edges: card → each of its themes (thin, keyword colour, low opacity). Bridge cards (two or more themes) get a ring in their
   second theme's colour, as before.
3. **Layout:** `forceLayout` with hubs heavier (bigger radius, stronger links) and `groupPull` so core cards cluster round their hub
   and bridge cards sit between hubs. Same input → same picture.
4. **Interaction and animation:** selecting a hub highlights its cards and edges (others `is-faded`), animates its edges, shows card
   names for its cards, and smoothly fits the view to that theme (~500 ms; instant with reduced motion). Selecting a card selects that
   card (existing behaviour) and highlights its themes. Hubs and cards appear with a short staggered fade/scale on first render (`motion`).
5. Keep the theme side panel (definition, Cards / Core / Bridges / Strength, bridge and core lists, gaps) with full names.

## Focus view
1. **Canvas:** the centre card as a large node (art, full name, Synergy score, Links, Rank), depth-1 cards on a ring grouped by the
   keyword that links them (`ringPositions` per group arc, with a gap between groups), each a card node with its full name. Edges from the
   centre to each linked card, coloured by the linking keyword, with the group's keyword name shown once per group (a label node or an
   edge label on the group's middle edge).
2. **Changing centre** (clicking a linked card, using "Find a card", or the Card chip) **animates**: nodes that stay move smoothly to
   their new positions, new ones fade in, removed ones fade out (React Flow node transitions from `graph.css` plus `motion` for
   enter/exit). Then fit the view. Instant with reduced motion.
3. Keep "Linked through" pills (full keyword names, counts; selecting one filters the ring to that group), the "Find a card" search,
   the "Card insight →" link, the URL state, and the zero-link state text.

## Both views
Every node is focusable with a descriptive `aria-label`; keep visually hidden lists mirroring the graphs; no horizontal page scroll at
375 px; read colours only from tokens and keyword colours.

## Acceptance
Commands in `WEB-COMMON.md` with `tests/synergy-themes-focus.spec.ts tests/synergy.spec.ts`. The new spec must cover:
- Themes: a hub per theme in `deck-1.json` with its full name; selecting a hub fades a card outside it and opens the theme panel;
- Focus: the centre card's full name is shown; clicking a linked card makes it the new centre (URL `card=` changes) and the old centre
  is still on screen as a linked card when it links back;
- the zero-link state for a card with no links; "Linked through" pill filters the ring;
- no horizontal page scroll at 375 px on both views.
Also run the whole suite (`pnpm test:e2e`) and report its result; only your files should need changes for it to pass.
