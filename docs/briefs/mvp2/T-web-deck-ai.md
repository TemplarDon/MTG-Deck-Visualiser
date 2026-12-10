# Agent T · web: AI review and status on the Deck page

Read `docs/briefs/STANDING-RULES.md`, then `docs/briefs/WEB-COMMON.md`, and follow both. The MVP1 rule "no AI features" in
WEB-COMMON no longer applies to you. The AI is **never** something the user has to check: no confirm, rate or correct controls.

**Goal:** show the AI's deck summary and its progress on the Deck page, offer the optional deep review, show AI tags with their
reasons in the card side panel, and link cards to the new Card insight page.

**You own:** `web/src/components/deck/AIReview.tsx` (new), `web/src/components/deck/AIStatusBar.tsx` (new),
`web/src/components/deck/ai.module.css` (new), `web/tests/deck-ai.spec.ts` (new), and these edits only:
`web/src/app/decks/[id]/page.tsx` (place the two new components; poll while the AI is busy),
`web/src/components/deck/CardPanel.tsx` (tag sources and reasons, "Card insight →" link),
`web/src/components/synergy/FocusView.tsx` (a "Card insight →" link next to the centre card, nothing else).

**Read first:** `contracts/api.yaml` (`DeckDetail.ai`, `/decks/{id}/review` GET and POST), `contracts/common.yaml` (`AIStatus`,
`DeckReview`, `ReviewSection`, `Tag.source`/`reason`), `web/src/api/client.ts` (`api.getReview`, `api.requestReview`),
the existing Deck page files in `web/src/components/deck/`, `web/mock/server.mjs` (header: AI mock behaviour).

## AIStatusBar (top of the Deck page, under the header)
From `deck.ai`:
- `queued` / `running`: "AI is reading your cards… <cards_done> of <cards_total>" with a thin progress bar.
- `ready`: nothing (hide the bar).
- `off`: muted line "AI is off. Add an API key to .env to turn it on." (no link, no button).
- `over_budget`: warn line "This month's AI budget is used up. Results already made still show."
- `failed`: warn line with `deck.ai.message`.
While `queued` or `running`, re-fetch `api.getDeck(id)` every 5 s (stop when it isn't busy, when the page is hidden, or on unmount),
so tags and the summary appear by themselves.

## AIReview (a panel above the card stacks)
- Title "AI summary" with a small label "AI · <model>" and the caveat line "Written by AI from the analysis above. Bracket and power
  are calculated by rules."
- Load `api.getReview(id, "summary")`. `ready` → the sections: heading (h3) and body; body lines starting with "- " become a list.
  `queued`/`running` → skeleton and "Writing the summary…" (poll every 5 s until ready/failed). `off`/`over_budget`/`failed` →
  one muted line with the message. Collapsible (open by default), remembering the choice in localStorage (wrap in try/catch).
- "Deep review" button under the summary (only when the summary is ready): calls `api.requestReview(id, "deep")`, then polls
  `api.getReview(id, "deep")` every 5 s; shows its sections under the heading "Deep review" when ready. On page load, if a deep review
  is already `ready`, show it directly. Label the button "Deep review (uses a larger model)".

## CardPanel changes
- Tag rows show the source like Card insight does (Rules text, Scryfall tag, Card type, AI) and, for AI tags, the reason in muted text.
- The section title "Keyword tags · rules" becomes "Keyword tags".
- Add a "Card insight →" link to `/decks/{id}/cards/{oracle_id}` next to the existing "Focus graph →".

## Acceptance
Commands in `WEB-COMMON.md` with `tests/deck-ai.spec.ts` and the existing `tests/deck.spec.ts` (it must still pass). The spec must cover:
- the AI summary shows its 4 headings from the mock, with the "Written by AI" caveat;
- pressing "Deep review" shows the deep review sections within 10 s (the mock finishes it after ~2 s);
- the card panel for Korvold shows a tag labelled "AI" with its reason, and its "Card insight →" link goes to `/decks/1/cards/<oracle id>`;
- with the mock answering `ai.state` `ready`, no status bar is shown;
- no horizontal page scroll at 375 px.
