# Agent H · web: My decks and Import

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both.

**Goal:** build the My decks page and the Import page from the v4 mockups, wired to the API.

**You own:** `web/src/app/page.tsx` (replace the placeholder), `web/src/app/import/**`, `web/src/components/home/**`,
`web/src/components/import/**`, `web/tests/home.spec.ts`, `web/tests/import.spec.ts`.

**Read first**
- `docs/reference/mockups/V4Home.dc.html` and `docs/reference/mockups/V4Import.dc.html`: copy their layout, spacing, sizes and wording.
  (They are mockup files: the visible markup is inside `<x-dc>`; `{{...}}` are placeholders filled by the script at the bottom,
  whose `renderVals()` shows every state and its exact text.)
- `contracts/api.yaml`: `GET /decks`, `GET /import/sources`, `POST /imports`, `POST /imports/{id}/answers`, and their schemas
- `web/src/api/client.ts`, `web/src/components/ui/*`, `web/mock/server.mjs`, `web/mock/data/decks.json`, `import-ready.json`, `import-needs-input.json`

## My decks (`/`)

- Heading "My decks" and a sub-line `"<n> Commander decks saved on this computer"` (singular for 1).
- "Import a deck" primary button → `/import`.
- Table (as in the mockup): Deck (name, then `"<commander names> · <opened today | opened N days ago | imported …>"`, linking to
  `/decks/{id}`), Colours (`ManaPips`), Bracket (`BracketChip` with `B<n> <name>`, then a note: target set and `over_by > 0` →
  `"aim <target> · <over_by> over"` in warn colour; target set and not over → `"matches your aim"` in ok colour; no analysis →
  dashed "Not rated" chip), Power (`7.0` mono + ` / 10`, or `n/a`), Source (`Archidekt link`).
- `pending_imports` appear as extra rows after the decks: name (or the URL), `reason` in warn colour, linking to `/import?resume=<id>`.
- Empty state (no decks, no pending): a short sentence and the Import button.
- Footer line from `GET /system/status`: `"Card data refreshed <date of the newest source loaded_at, e.g. Mon 7 Dec>."` Skip it if the call fails.

## Import (`/import`)

Layout from V4Import: left column "Bring in a Commander deck" with the link form; right column the preview panel; intent questions below.

1. **Link box** + "Fetch deck" button (Enter submits). Under it the supported-sites list from `GET /import/sources`:
   supported sites with a check mark, others as `"<name> · <note>"`. **There is no paste box and no file drop in MVP1**: leave out
   the mockup's "Or paste a list / drop a file" section entirely.
2. **Fetching:** button disabled with "Fetching…", the right panel shows the mockup's skeleton and `"Reading the deck and matching cards. Usually a few seconds."`
3. **Errors** (422 from `POST /imports`), shown under the link box with the input border in warn colour:
   - `unsupported_site`: title `"<Site> links aren't supported yet"` (EDHREC: `"EDHREC links can't be imported"`) and the API `message`.
   - `deck_not_public`, `invalid_url`, `fetch_failed`, `fetch_timeout`: the API `message`.
   - 503 / network: `"The app's server isn't responding. Check that Docker is running."` with a Try again button.
4. **Ready** (`status: "ready"`): right panel "Found on Archidekt", deck name, `"Commander: <names> · <colour names>"`, rows:
   Cards `card_count / 100` (ok colour when 100, warn otherwise), Printings matched `matched_count of line_count`, Colour identity
   (`"<letters> · all fit"` or `"<n> cards outside"` in warn), Maybeboard `"<n> kept aside"` (only when > 0).
   "Bracket signals found": `GC <n> Game Changers` (list names on hover/title) and `CB <n> two-card combo(s)`; when both are 0 show
   `"No Game Changers or two-card combos"`.
5. **Target bracket picker** ("What bracket are you aiming for?", optional): six options 1–5 and "?" (Not sure) as in the mockup.
   Pre-select `edh_bracket` when the preview has one (show `"Pre-filled from the bracket set on the Archidekt deck."`), else "?".
   If the chosen target is below 4 and the preview has 4+ Game Changers or a two-card combo, show the mockup's warning
   (`"This list has <n> Game Changers..., which puts it in Bracket 4. You can still import. Bracket check will show what to cut."`).
6. **Intent questions** (shown once a target is chosen, optional): "On a good draw, which turn does it win or take over?"
   (By turn 4 / Turns 5–6 / Turns 7–8 / Turn 9+ → `by_4`, `5_6`, `7_8`, `9_plus`); "Is it built for competitive (cEDH) play?" (Yes/No);
   and only when `two_card_combos > 0`: "When do you go for the combo?" (Early / Late / Not a plan → `early`, `late`, `none`).
7. **Needs input** (`status: "needs_input"`): if `needs_commander`, a radio list of `commander_candidates` (with small images)
   titled "Which card is the commander?"; for each `unresolved` card a radio list of its candidates plus "Leave it out". The
   "Visualise deck →" button stays disabled until every choice is made.
8. **"Visualise deck →"**: `POST /imports/{id}/answers` with `commander_oracle_ids`, `picks`, and `intent`
   (`target_bracket` null for "?"). On `done` → `router.push("/decks/<deck_id>")`. If it comes back `needs_input`, show the remaining choices.
9. `/import?resume=<id>`: load `GET /imports/{id}` and continue from its state.

## Acceptance

Run the commands in `WEB-COMMON.md` with `tests/home.spec.ts tests/import.spec.ts`. The specs must cover:
- My decks renders every deck from the mock with its bracket chip and power, and the pending import row.
- Typing an Archidekt link and pressing Fetch shows the "Found on Archidekt" panel with the card count and the Game Changers count.
- A Moxfield link shows the "aren't supported yet" title; an EDHREC link shows "EDHREC links can't be imported"; a link containing
  `private` shows the not-public message.
- Choosing target 2 on a preview with Game Changers shows the Bracket 4 warning.
- A link containing `nocommander` shows the commander picker; "Visualise deck →" is disabled until one is picked, then navigates to `/decks/1`.
- No horizontal page scroll at 375 px wide on both pages.
