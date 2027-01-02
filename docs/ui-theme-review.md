# UI review: theme, UX and layout

2 January 2027. I reviewed the live app (localhost:3000, built images) at 1440×900 on desktop, using the Tasha Happy Gaming deck: My decks, Import, Deck, Synergy (Balance and Themes), Suggestions and Chat. I also read `styles/tokens.css`, `app/globals.css` and the component CSS. No code was changed.

**Mockups:** you can compare each suggestion side by side on the v6 page of the design canvas (https://claude.ai/artifact/XhLhgeTHRxSCpebTUQrRzJ). The current app is on the left and the proposal is on the right, for the deck page, colour roles, deck tint, My decks, Synergy and Import. Source copies are in [mockups/theme-review/](mockups/theme-review/).

The earlier review (docs/archive/ui-ux-review.md) was about fixing problems. This one asks how the app could look like **its own thing** and less like a standard dark dashboard.

## Direction chosen: Commander Constellate, astral (2 January 2027)

You picked **Commander Constellate** as the app's name, for now, and an astral theme. "Commander" ties the name to the format, and "Constellate" comes from the Constellation ability word. The design is on the canvas page **v7 · Commander Constellate, astral**. It builds on the v6 proposals above (A1 to A4, B1 to B7). These parts of them change:

| Part | Before | Astral |
|---|---|---|
| Name and mark | "Deck Visualiser", two stacked card outlines | "Commander Constellate" in Nunito: "Commander" in 600, lighter, and "Constellate" in 800. In the large lockup, "Commander" sits above in gold. The mark is **Five colours**, picked from eight options on the canvas: the five mana colours (W U B R G), each joined to a gold four-point commander star at the centre. It reads down to a 16px favicon, on a dark square in light browser tabs. |
| Ground and panels | Charcoal `#111318`, `#1a1d24` | Night indigo `#0b0e1a`, dusk `#141a2e`, with borders `#283152` |
| Action colour (A1) | Amber `#f0a04b` | Starlight gold `#f3c969`, used only for buttons, links and the commander star |
| AI colour (A1) | Proposed violet | Nebula `#d6a8ff` on `#2a1f44` |
| Warning (A1) | Proposed `#f4895e` | Flare `#ff8f6e`, with a triangle mark |
| Chart colour (A2) | Deck tint | Unchanged: the tint comes from the commander's colour identity |
| Headings (A5) | Proposed Fraunces, then Cormorant Garamond | Nunito, chosen by you, for the wordmark, page titles, section headings and deck names, replacing Space Grotesk. Body text stays IBM Plex Sans, and numbers stay in Plex Mono. |
| Motifs | None | A static star field and constellation lines in the top bar, banners and empty space, and a divider with a star between sections. Synergy Themes is drawn as a constellation: themes as named stars, cards around them, and gold dashed lines for cards that bridge themes. |

**Rules that carry over.** No stars, glows or sparkles on card pictures (see the readability rule). No purple gradient washes across panels. Nunito is not used for long body text.

**A rename would touch:** the `<title>` and description in `app/layout.tsx`, the brand in `AppHeader`, the favicon and `metadata`, the README, and the live address (mtg-ai.tamagodon.com) if you want the new name there too.

## Summary

The app is tidy and consistent. Tokens are respected: only 6 hex colours appear outside `tokens.css`. Focus rings, reduced motion and the card back behind loading pictures are all handled. But apart from the card pictures, nothing on screen says Magic: a charcoal background, one amber accent and Space Grotesk headings could belong to any analytics app. Three changes would do the most:

1. **Give amber one job.** Right now it marks actions, selection, warnings, AI, links and chart bars all at once.
2. **Let the deck set the colour.** Each deck page takes a tint from the commander's colour identity and shows real mana symbols.
3. **Free up the top of the deck page.** Cards start at y ≈ 1190 on a 900px screen. Passing checks and a repeated title take space before the AI summary.

## Findings

Effort: S is under an hour, M is a few hours, L is a day or more. These are estimates.

### A. Theme and identity

| # | Finding | Suggestion | Effort | Where |
|---|---|---|---|---|
| A1 | **Amber has too many meanings.** `var(--accent)` appears 54 times in 16 CSS files. It is used for primary buttons, the active synergy view, selected chips, links, the AI tag, the mana curve, synergy bars and the "trying" state. `--warn-text` (#f0c089) and `--accent-soft-text` (#f7d6ae) are nearly the same hue. As a result, the "B4 High-Power · 2 over" warning on My decks looks like a selected chip, and on the Synergy page the amber Balance tab competes with real buttons. | Split roles into tokens: `--action` (amber, used only for buttons and primary links), `--select` (a neutral light border or underline), `--ai` (its own hue, such as a cool violet, for the AI tag, AI pill and "Explain with AI"), `--warn` (a clearly redder orange) and `--data` (chart bars, see A2). | M | `tokens.css`, `AiKeyword.module.css`, `deck.module.css:46,305`, `synergy.module.css` |
| A2 | **Every deck looks the same.** Tasha (UB) and a mono-green deck get the same amber curve, bars and header. The mana tokens (`--mana-*-bg`) already exist but are used only for the small pips. | Set `--deck-tint` on the deck layout from the commander's colour identity. Use it for the curve bars, synergy and balance bars, the active deck-tab underline and a thin segmented stripe at the top of the deck bar (one segment per colour, not a gradient). Buttons stay amber, so actions look the same everywhere. | M | `AppHeader.tsx` deck bar, `deck.module.css`, `balance.module.css` |
| A3 | **Colours are shown as letter circles** ("U", "B"). Card insight shows raw `{4}{G}{U}` text (this was finding 9 last time). | Draw real mana symbols from Scryfall's symbology SVGs, copied locally the way `/card-images` does, so there are no 265 ms round trips. Use them in the deck bar, My decks, card insight, the curve axis and Suggestions. This one change does the most to make the app feel like Magic. | M | `components/ui/index.tsx:14`, `CardInsight.tsx` |
| A4 | **Commander art is a 40px thumbnail.** It is the most distinctive picture in each deck, and it is hidden. | Use Scryfall's `art_crop` as a wide banner behind the deck-page header: darkened towards the left where the title and stat tiles sit, and never behind card pictures (see the readability rule). On My decks, a small art strip on each row would turn the table into a shelf of decks. | M | `DeckHeader.tsx`, `home/DecksTable.tsx` |
| A5 | **The headings font is generic.** Space Grotesk plus Plex is a very common "tech" pairing. | Keep Plex Sans for body text and Plex Mono for numbers, which is a good choice. Move only `--font-display` to a serif with some character (Fraunces or Newsreader, at weights 600 and 700) for page titles and deck names. That echoes card titles without copying Magic's own typeface. It is a one-token change, easy to try and to revert. | S | `layout.tsx`, `tokens.css:41` |
| A6 | **Panels are all flat boxes of the same weight.** The bracket and power panels, the AI summary and the checks all look alike, so nothing leads the eye. | Give the two "verdict" panels (Bracket, Power) a frame treatment: a 1px inner line inset 3px, like a card frame, and a slightly raised surface. Leave everything else flat. | S | `BracketPanel`, `PowerPanel` |

### B. Layout and UX

| # | Finding | Suggestion | Effort | Where |
|---|---|---|---|---|
| B1 | **Passing checks take about 170px.** Seven "Pass" boxes, all green, all saying the deck is fine. | When every check passes, collapse them to one line such as "7 of 7 checks pass · Cards, Lands, Ramp …", with a button to expand. Show failing checks in full. This is within the "keep cards high" rule and moves nothing. | S | `HealthChecks.tsx` |
| B2 | **The deck name and stats appear twice.** The deck bar shows the name, commander, Bracket 2, Power 5.0 and 100 cards, and the page below repeats the name as an H1 along with bracket, power and cards. | Keep the deck bar, since you asked for it. On the Deck tab, change the H1 row to just the action row (Re-check, Delete, Group by, View). That saves about 60px. | S | `DeckHeader.tsx` |
| B3 | **The AI summary is long when open.** Three columns plus "Three weak spots" end at about y ≈ 1100. | Keep it where it is, as decided. Show the Game plan paragraph plus a "Read all" button, and keep the state you already remember. | S | `deck/AIReview.tsx` |
| B4 | **There are four styles of tab or segmented control.** The deck tabs use an underline. The Synergy views are large filled amber blocks with subtitles. Suggestions uses a filled amber toggle. Group by and S/M/L use a flat segmented control. | Use one segmented control everywhere, with a neutral fill and the selected option shown by a raised surface or the deck tint. Use the deck-tab underline style only for page-level tabs. | M | `synergy/SynergyPage.tsx`, `suggestions.module.css`, `deck.module.css` |
| B5 | **There are too many chips.** Themes shows about 30 keyword chips in 5 rows, which pushes the graph below half the screen. Suggestions has 14 filter chips in 2 rows. | On Themes, show the top 8 themes and put the rest behind a "23 more" menu (the Deck page already does this with "23 more"). On Suggestions, keep Engine gaps plus the card-type chips, and move the role chips (Ramp, Removal, Tutors, and so on) into a second "Role" menu. | M | `themes/`, `SuggestionsPage.tsx` |
| B6 | **My decks is a bare table** in a mostly empty page. | See A4: deck rows with an art strip, mana symbols and bracket/power shown as small meters. A card-grid option could come later. This is the first screen people see, so it sets the tone. | M | `home/` |
| B7 | **The Import page is sparse, and the site list is noisy.** Five "Coming later" pills sit next to a single working source. "Visualise deck" sits far to the right, away from the flow. | Replace the pills with one line: "Archidekt now · Moxfield, TappedOut, Deckstats, MTGGoldfish later". Put "Visualise deck" under the preview panel, where the eye ends up. | S | `import/InputCard.tsx`, `ImportFlow.tsx` |

### C. System hygiene (makes A and B cheaper)

| # | Finding | Suggestion | Effort | Where |
|---|---|---|---|---|
| C1 | There are 13 font sizes from 10px to 34px. Twelve rules are set below 12px, including the 10px curve labels and the AI tag. | Add type tokens (`--text-xs: 12px`, `sm 13`, `md 14`, `lg 16`, `xl 20`, `2xl 30`) and a 12px minimum. | M | all CSS modules |
| C2 | The radius tokens exist, but about 60 radii are hard-coded (3, 4, 6, 7, 8, 10, 12px). There are 8 different box-shadows. | Map the radii onto the 3 existing tokens and add `--shadow-1` and `--shadow-2`. | S | all CSS modules |
| C3 | The graph colours are hard-coded in TypeScript (`Lab2D.tsx:117,170,244`, `labGraph.ts:43`, `model.ts:13`), so a theme change would skip the canvases. | Read them from CSS variables with `getComputedStyle` once on mount. | S | `synergy/lab/`, `synergy/model.ts` |

## What already works

- The token discipline is real, with almost no stray colours.
- Numbers use mono, which makes stats quick to scan.
- The dark surfaces step up clearly from background to surface to raised.
- The Chat page's three columns (conversations, thread, "What if" before and after) are clear and feel like their own tool.
- Balance shows counts and leaves the judgement to the player, as intended.
- Card pictures stay free of overlays, and the tilt is subtle.

## Suggested order

1. A1 (amber roles), then B1 and B2. These are small, and they make every page calmer.
2. A3 (mana symbols) and A2 (deck tint). This is the biggest change to the app's character.
3. A4 and B6 (commander art and a deck shelf on My decks).
4. A5 as a quick experiment. Try the serif on headings and keep it only if you like it.
5. C1 to C3 during any of the above.
