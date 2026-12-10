# Agent X · web: Keyword map rebuilt with React Flow

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both. Two changes to WEB-COMMON for you:
the AI rule no longer applies, and you **may** use `@xyflow/react` (React Flow 13) and `motion` (Motion 14), both already installed.
React Flow 13 is newer than your training data: read `web/node_modules/@xyflow/react/dist/index.d.ts` for exact prop names
(for example dark mode is `forceColorMode="dark"`, not `colorMode`).

**Goal:** Donovan finds the current Keyword map cluttered: with the real 57-keyword list a deck has ~35 keywords, the circle layout
overlaps, and nodes show two-letter codes. Rebuild the **Keyword map view** of the Synergy page as an interactive, animated graph with
**full keyword names** (no two-letter codes as the main label).

**You own:** `web/src/components/synergy/KeywordMapView.tsx` (rewrite), new files `web/src/components/synergy/keywordmap/**`,
and `web/tests/synergy-map.spec.ts` (new). You may also edit the keyword-map tests in `web/tests/synergy.spec.ts` (the map test,
and the "keyword selected on the map stays in the Keyword chip" test) so they work with the new view.
Do not touch ThemesView, FocusView or the other synergy files (agent Y owns them), nor shared files.

**Read first:** the current `web/src/components/synergy/KeywordMapView.tsx` (its props, the side panel, the pair panel and the chips
are the behaviour to keep), `web/src/components/synergy/SynergyPage.tsx` (how views get data and selection),
`web/src/components/graph/GraphCanvas.tsx`, `web/src/components/graph/layout.ts`, `web/src/components/graph/graph.css`,
`web/mock/data/deck-1.json` (`analysis.keyword_map`, `analysis.keywords`: real data, 38 keywords, 47 pairs).

## What to build
1. **Canvas:** use `GraphCanvas` (height 640 px desktop, 460 px under 640 px wide) with custom node and edge types.
2. **Keyword nodes** (a custom node component): a rounded pill showing the **full keyword name** in readable text (14 px, never
   truncated with an ellipsis; wrap to two lines if needed), the card count in a small mono badge, the two-letter code as a small
   secondary tag, a left colour bar or border in the keyword's colour, and a subtle glow ring when selected. Width grows with the name
   (min 120 px). Engine keywords look solid; support keywords (`engine: false`) look outlined/muted.
   Size: scale padding/font a little with card count so big themes read as bigger, within 0.9×–1.3×.
3. **Layout:** `forceLayout` from `graph/layout.ts` over the keywords with `in_rule` true, links = `keyword_map.pairs` with
   `strength` growing with `weight`, collision radius from the pill's approximate width. Keywords with `in_rule == false` are NOT graph
   nodes: keep the "Not in a rule yet: …" line under the canvas, with full names.
4. **Edges:** a custom edge (straight or simple bezier) whose stroke width grows with `weight` (1–8 px, log scale) and colour is a
   blend/neutral; a small pill label with the weight at the midpoint (`EdgeLabelRenderer`), shown only when the edge is selected,
   hovered, or touches the selected keyword (so 47 labels don't clutter the view). Clicking an edge label (or the edge) opens the
   existing pair panel.
5. **Selection and animation:** selecting a keyword (click, or Enter/Space when focused) highlights it and its neighbours, fades the rest
   (`is-faded` class from graph.css), animates the connected edges (`animated: true`), and smoothly centres the view on it
   (`useReactFlow().setCenter` or `fitView` on the neighbourhood, ~500 ms; instant with reduced motion). Clicking the empty canvas
   clears the selection. Nodes fade/scale in once on first render with `motion` (skip with reduced motion).
6. **Keep** the existing side panel (keyword definition, "Connects to", card list), the pair panel, the context chips and the URL state.
   Use full keyword names there too.
7. **Accessibility:** every node is focusable with an `aria-label` like "Sac outlet, 8 cards, engine keyword"; keep a visually hidden
   list mirroring the graph. Mobile: the canvas still works (pinch/drag), and nothing causes horizontal page scroll.

## Acceptance
Commands in `WEB-COMMON.md` with `tests/synergy-map.spec.ts tests/synergy.spec.ts`. The new spec must cover:
- every `in_rule` keyword in `deck-1.json` appears as a node showing its **full name** (assert the text, e.g. "Artifact payoff");
- clicking a keyword marks it selected, fades a non-neighbour (`is-faded` class) and shows the side panel with its definition;
- clicking a pair edge label (or edge) opens the pair panel "<A> × <B>";
- the "Not in a rule yet" line lists full names;
- no horizontal page scroll at 375 px.
Also run the whole suite (`pnpm test:e2e`) and report its result; only your files should need changes for it to pass.
