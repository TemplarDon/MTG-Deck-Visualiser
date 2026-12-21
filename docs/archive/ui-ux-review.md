> Exported from Claude artifact: https://claude.ai/artifact/2dYWkm39xGSqpbFgVuAkfH
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# UI/UX review: MTG Deck Visualiser

Dec 14, 2026

Fix the three P1 items first: the Focus graph cannot be read at its default zoom, the graph views do not fit the screen, and the AI text pushes the card list far down the deck page.

The review covers the live app at 1440px, 1280px and 390px widths. A reviewer agent (`.claude/agents/ui-ux-reviewer.md`, running on Haiku) applied seven UI/UX skills to 17 screenshots and the code. I checked its findings, dropped the wrong ones and added what it missed. Figma was not reviewed because there is no link or access yet. No app code was changed.

## Findings

Effort: S is under an hour, M is a few hours. These are estimates.

| # | Priority | Finding | Suggested fix | Effort | Where |
| --- | --- | --- | --- | --- | --- |
| 1 | P1 | Focus graph names and link labels are far too small to read. Theme cards are unnamed circles. | Set a readable minimum zoom, show the strongest partners first, name cards on hover | M | `graph/GraphCanvas.tsx:98` |
| 2 | P1 | Graph views overflow the window. Focus is 2116px tall in a 900px window, so half the graph is hidden. | Size the canvas to the window and shorten the header and chip rows | M | Focus, Themes, Keyword map |
| 3 | P1 | The AI summary and deep review are open by default and repeat four headings. The card list starts about 2000px down. | Collapse both by default | S | `deck/AIReview.tsx:218` |
| 4 | P2 | Unfinished imports cannot be removed, and "Ready to finish" is not explained. | Add delete and a "Resume import" label. Needs a new API endpoint. | M | `home/DecksTable.tsx:62` |
| 5 | P2 | Card columns are cut off at the right of the deck page. | Add a visible scroll cue or wrap the columns | M | `deck/deck.module.css:89` |
| 6 | P2 | Text goes down to 9px. The deck page has 258 text runs under 12px. | Use 12px as the minimum | M | `themes/themes.module.css:25` and others |
| 7 | P2 | Unselected Keyword map pills are too faded to read, and the minimap covers a selected node. | Fade less, and move or hide the minimap | S | Keyword map (cause not checked) |
| 8 | P2 | The keyword and card chips look like filters but switch views. | Add an arrow and a clearer row label | S | `synergy/SynergyPage.tsx:126` |
| 9 | P3 | Card insight shows "Commander · Commander" and raw mana text such as {4}{G}{U}. | Remove the duplicate and draw mana pips | S | `insight/CardInsight.tsx:96`, `:104` |
| 10 | P3 | The synergy tab bar touches the chip row below it. | Add a bottom margin to the header | S | `synergy/synergy.module.css:4` |
| 11 | P3 | Info buttons are 22px, under the 24px accessibility minimum. | Enlarge the click area | S | `ui/KeywordInfo.module.css` |
| 12 | P3 | Graph lab draws a small cluster in a large empty canvas. This came from a headless browser, so check it on your screen. | Fit the graph to the canvas | M | `synergy/lab/Lab3D.tsx` |
| 13 | P3 | Narrow widths: the deck table hides Power and delete, and the Focus graph sits below three panels. The app only listens on this PC, so phones cannot reach it. | Stack rows and put the graph first | M | `home/home.module.css:12` |
| 14 | P3 | Import shows the same "add a deck" message twice. | Keep one | S | `import/PreviewPanel.tsx:98` |

## Screenshots

Findings 1 and 2: the Focus graph at 1440x900.

&#91;image: Focus graph\]

Finding 1: Theme cards without names.

&#91;image: Themes view\]

Findings 3 and 5: the full deck page.

&#91;image: Deck page\]

Finding 4: unfinished imports in My decks.

&#91;image: My decks\]

Finding 7: the Keyword map.

&#91;image: Keyword map\]

Finding 9: Card insight.

&#91;image: Card insight\]

## What works, and what was not checked

- The deck summary tiles and the Pass checks are easy to scan.
- The empty state gives a clear next step, and the keyboard focus ring is visible.
- Not checked: full keyboard path, screen reader names, measured colour contrast, loading states, the import choices step, and hover or motion.
- Real-product comparisons were skipped because the uxkin connector needs authorising.
