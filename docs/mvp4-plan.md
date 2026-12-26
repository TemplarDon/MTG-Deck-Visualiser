# MVP4 plan: card suggestions, then chat

Dec 26, 2026. Proposal, waiting for Donovan's go-ahead. Nothing here is built.

The approach is Donovan's (2026-12-26): two kinds of suggestion, **Engine** and **EDHREC**. It replaces the scoring idea in [tech-design.md](tech-design.md) section 4.1. The screens are the v5 Suggestions and Chat [mockups](mockups/v5/README.md).

## Engine suggestions

Find where the deck's payoffs and enablers are out of balance, then search Scryfall's Tagger tags for the missing side.

1. **Count both sides.** For each curated keyword that can pay off, count the deck's payoff cards and the cards that enable it, using the relations in `keywords.yaml`.
2. **Find the gaps.** Only keywords in the deck's main themes count.
   - *Short of enablers:* 3 or more payoffs, with fewer than 2 enablers each.
   - *Short of payoffs:* 6 or more enablers, with fewer than 1 payoff for every 3.
3. **Search for the missing side.** Take every legal card in the deck's colours that has the missing role. Roles come from the Tagger tags and rules text the engine already uses.
4. **Use the themes.** Rank the results by how much each card also supports the deck's themes, using the deck's theme percentages and the existing points (payoff 3, enabler 2, type 1). Creature type themes count too.
5. **Popularity settles close calls.** The theme points are multiplied by a factor from the card's overall EDHREC rank, which comes with the Scryfall data.

Each suggestion says why it is there, for example: "You have 26 theft cards and 1 payoff. This pays theft off."

The numbers in step 2 are general starting values. They were not fitted to any deck.

## EDHREC suggestions

The cards EDHREC recommends for the commander, minus those already in the deck, shown as their own list and labelled EDHREC. A card on both lists is marked, since two methods agree on it.

**Open problem: getting the data.** EDHREC appears to have no official API. Other tools read undocumented addresses that its own site uses, and those can change without notice. Its terms could not be read automatically, so whether that use is allowed is unverified.

| Option | What you get | Catch |
| --- | --- | --- |
| Ask EDHREC for permission | The real picks | Waiting for an answer |
| Stand-in from Scryfall's EDHREC rank | Popular cards in the deck's colours | Overall popularity, not picks for this commander |
| Link to the commander's EDHREC page | No data use at all | Nothing is mixed into the app |

Recommended: build the Engine list first, link to EDHREC beside it, and ask EDHREC for permission meanwhile. The list is added once the answer is yes.

## Trial of the Engine method

Run read-only on six decks. The decks only checked the logic; nothing was set from them.

**It finds sensible cards.** A theft deck with 26 enablers and 1 payoff was offered Agent of Treachery and Thieving Amalgam. A landfall deck was offered Avenger of Zendikar and Scute Swarm.

**Hidden-card test.** Each engine card was hidden in turn and ranked among all legal cards that share a theme with the deck. Lower is better.

| Deck | Themes only | Themes and popularity | Popularity only |
| --- | --- | --- | --- |
| Tasha | top 2.9% | **top 1.4%** | top 11.3% |
| Korvold | top 7.1% | **top 1.9%** | top 3.3% |
| Be'lakor | top 12.9% | **top 2.3%** | top 6.4% |
| Teysa | top 9.8% | top 3.5% | **top 2.7%** |
| Xolatoyac | top 9.7% | **top 4.7%** | top 6.3% |
| Ragost | top 12.8% | **top 4.9%** | top 5.2% |

The test covers the theme ranking, not the gap finding, and it favours cards people already play.

**Two problems it showed**

- **False gaps.** Tap abilities came up short of enablers in all six decks, because every mana rock counts as a tap payoff. Other gaps were for themes the deck does not have. Hence the main-themes rule in step 2; mana rocks should also stop counting as something that needs untappers.
- **Tiny pools.** Only 5 cards in Tasha's colours pay theft off. When a pool is small, the list should be short instead of padded.

## Swaps

Every suggestion comes with a card to cut: the card that supports the themes least, taken from the side of the gap that is oversupplied where possible. Never the commander, never part of a complete combo, and never one that takes a health check below its minimum. Cards that would break the target bracket are not suggested.

## Build order

| Step | What | Done when | Effort |
| --- | --- | --- | --- |
| 1 | Engine gaps, search and ranking in `deck-analysis-service`, plus a command for the hidden-card test | Each suggestion is legal, in colour, and names its gap | M |
| 2 | Cuts and what-if: analyse a changed list without saving it | Bracket, power and synergy show before and after | M |
| 3 | Suggestions page: Engine and EDHREC sections, trial list, "Copy the changes" | Works fully with AI switched off | M |
| 4 | EDHREC list | Permission is settled | S |
| 5 | AI writes a clearer reason per swap, on a button press, with a daily limit | It can only name cards already suggested | S |
| 6 | Chat, planned separately | See [mvp3-mvp4-plan.md](mvp3-mvp4-plan.md) | L |

The page never edits a saved deck or Archidekt. Prices are approximate US dollars from the Scryfall data.

Dropped from the earlier draft: separate lists for finishing combos, reaching a bracket, and filling ramp, draw or removal. They can come back later if missed.
