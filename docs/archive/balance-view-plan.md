# Balance view plan

Dec 27, 2026. Built and live since Dec 27, 2026. Mockup: [mockups/balance/index.html](../mockups/balance/index.html), with real data from two decks (open it in a normal browser).

## Why

The Keyword map shows how a deck is connected, but not much that helps with building it: its lines count card pairs, it leaves out connections with an empty side, and it doesn't show how many cards enable a theme and how many pay it off. The Balance view shows both sides of each main theme and offers cards for either one.

## Agreed with Donovan

- Show the counts and **let the player judge them**. No short, balanced or over labels, targets or "missing" markers.
- **Offer cards for both sides** of every theme, not only the side the rules think is short.
- **Remove the Keyword map** and its code. Its data stays, because the Graph lab, the page header and the chat use it.
- **Leave the Suggestions page as it is** for now.

## What the player sees

Balance is the first tab on Synergy.

- **Rows:** one per payoff keyword in the deck's main themes, with its enabler and payoff counts and one block per card. Biggest theme first, then most cards.
- **Side panel** for the selected row:
  - what counts as an enabler and a payoff there
  - cards to add, with an Enablers / Payoffs switch
  - the deck's own cards on each side, strongest links first, marked if they are on the cut list
- **Trial list:** the same list the Suggestions page uses. A card being tried shows as an amber block in every row and side it fits. A card being cut shows as a faded block.
- A main theme whose rules have no two sides, such as Cast from exile, is named under the rows.

### Changes from the mockup

| Mockup | Build | Why |
| --- | --- | --- |
| "See all 10 in Suggestions" | "Show all 10", opening in the panel | Suggestions only lists the side it thinks is short, so there is no page to link to |
| Trial cuts not shown | Faded block, and the count goes down | The trial list has cuts too |
| Link strength 0 when the other side is empty | No number | There is nothing to link to |
| "See before and after" does nothing | Opens the trial list on Suggestions | It is already built there |

## How it works

No AI, no database change and no new analysis of saved decks.

**Same rules as Suggestions.** Main themes, enablers and payoffs come from the functions in `analysis/suggest.py` (`main_themes`, `feeders`, `pays_off`, `_enables`). Every row counts all its enablers, including those that count by card type alone. The shortage limits in `suggestions.yaml` are not used.

**Two requests, because the cards are slow.** The live Suggestions request took 6.6 s and 2.8 s on two decks (one run each, Dec 27). It loads and ranks every legal card the deck could add, which the counts don't need. That is nearly all of the time (see Results).

| Request | Returns | Loads |
| --- | --- | --- |
| `GET /decks/{id}/balance` | The rows: keyword, title, theme, wording for each side, and the deck's card ids on each side. Also the themes with no two sides. | First; the page shows as soon as it arrives |
| `GET /decks/{id}/balance/cards?trial=<ids>` | Up to 10 cards for each side of each row, and which rows and sides each one fits. The same fit for the trial cards named, since they may have come from Suggestions or Chat. | In the background; the panel shows placeholders until then |

Suggested cards are ranked as they are now (theme support times popularity) and stay within the deck's target bracket. A card can be offered in more than one row. Lands are left out, as in the gaps.

**In the web app.** Link strength per card is worked out from the deck's stored links: the average of its strongest links, up to five, to cards on the other side. Row titles such as "Sacrificing" are new wording in `suggestions.yaml`; keywords without one use their own name.

## Build order

| Step | What | Done when | Effort |
| --- | --- | --- | --- |
| 1 | **Analysis:** `analysis/balance.py` with the rows and the cards for each side. Split `prepare()` in `suggest.py` so the rows skip the candidate cards. Row titles in `suggestions.yaml`. | Counts match the mockup for both decks; the rows take under 1 s; Suggestions gives the same output as before | M |
| 2 | **API:** both requests in `contracts/`, run `gen.sh`, then the analysis and hub endpoints and the mock server | Both work through the hub, and a deck with an out-of-date analysis is analysed again first | S |
| 3 | **Balance tab:** `BalanceView` in `components/synergy`, first and default tab, shared trial list | Works as described above on both decks | M |
| 4 | **Finish:** update `analysis-engine.md` and `developer-guide.md`, run every test, deploy with `--build`, check on the live app | All tests pass and the live page has been looked at | S |

Steps run in order, since each one uses the one before.

### Details to get right

- `/synergy` without a view opens Keyword map today and will open Balance. Links that name a view keep working.
- Old links to the Keyword map open Balance.
- Hide the "Jump to" bar on this tab, to keep the rows high on the page.
- If the cards to add fail to load, the rows and the deck's own cards still work, with a retry in the panel.
- A deck with no main themes gets a short message, not an empty table.

### Tests

- **Analysis:** counts on both sides; a card on both sides; cards that count by type; a theme without two sides; creature type and AI-made keywords; the bracket limit; trial cards that are not in the offered lists; `suggest.py` unchanged in what it returns.
- **Hub:** both requests, an unknown deck, an out-of-date analysis, the analysis service being down.
- **Web:** new `synergy-balance.spec.ts` for the default tab, the switch, trying and removing a card, a trial made on Suggestions, an empty side, and failed card loading.

## Risks

- **A count is only as good as its tags.** "9 payoffs" for tap abilities includes cards that work fine without untappers. Listing the cards lets the player see that.
- **Enabler lists can be broad.** Every instant is an enabler for Spellslinger, so suggestions on that side are less specific.
- **Some sides have no cards to offer.** The payoffs for Tasha's "Cast below mana value" are empty; the panel says so.

## Not included

- Changing the Suggestions page. It still says which side is short, and still tells Spicy Lobster that its 9 cards with tap abilities could use about 18 untappers.
- AI explanations on this tab.

## Results

On the two decks in the mockup, the counts match it exactly. The counts took under 0.1 s and the cards to add about 3.5 s, nearly all of it for loading and tagging every card the deck could add. That work is kept for two minutes and shared with the chat's card search. The Suggestions output is unchanged.
