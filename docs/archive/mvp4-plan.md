# MVP4 plan: card suggestions, then chat

Dec 26, 2026. All steps are built and live since Dec 27, 2026, except step 4, the EDHREC list, which was dropped. See the [post-mortem](mvp4-post-mortem.md).

The approach is Donovan's (2026-12-26): suggestions from the deck's own **Engine**. It replaces the scoring idea in [tech-design.md](../tech-design.md) section 4.1. The screens are the v5 Suggestions and Chat [mockups](../mockups/v5/README.md).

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

**As built (step 1).** `analysis/suggest.py`, settings in `config/rules/suggestions.yaml`, served by `GET /analysis/{deck_version_id}/suggestions/engine` on the analysis service. Choices made while building:

- A theme is main at 10% of the deck's theme points, and the three biggest always are.
- Keywords feed each other only when their relation weight is 2 or 3; weight 1 is too loose.
- Mana rocks and other ramp do not count as tap payoffs here. The deck themes are unchanged.
- Instants, artifacts and the like do not ask for payoffs by their card type alone.
- AI-made and creature type keywords can have gaps too, and feed only themselves.
- Lands are not counted in the gaps and only suggested in their own category.
- At most 6 gaps with 10 cards each, and a card is listed once, under the first gap it fills.
- Without a target bracket, a card must keep the deck in its estimated bracket.

## Dropped: the EDHREC list

Dropped by Donovan on Dec 26, 2026. A second list was going to show the cards EDHREC recommends for the commander. It would need EDHREC's permission, which we are unlikely to get. The page keeps a plain link to the commander's EDHREC page, which uses none of their data. The popularity rank used in the ranking comes with the Scryfall data, so it is not affected.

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

**After building step 1**, the same test (`bash scripts/check-suggestions`) gives: Tasha top 1.3%, Korvold 1.7%, Be'lakor 2.3%, Ragost 2.9%, Teysa 3.4%, Xolatoyac 5.3%. It beats popularity alone on every deck but Teysa (2.7%). The figures differ slightly from the trial because AI-made keywords now count.

### Categories

Added Dec 26, 2026 at Donovan's request, next to the gaps and in the same response. Each category lists up to 10 cards:

- **By card type:** Creatures, Instants, Sorceries, Artifacts, Enchantments, Planeswalkers, Lands.
- **By job:** Ramp, Card advantage, Removal, Board wipes, Counterspells, Protection, Tutors.

A counterspell is good, but one that plays into the deck's themes is better: cards that support a main theme come first, ranked the same way as the gaps, and say which themes they support. Plain ones, most played first, only fill the room that is left. A card is in every category that fits, and also says which gaps it fills. The list of categories is in `config/rules/suggestions.yaml`.

**Decided (Donovan, Dec 26, 2026):**

- No places are kept for staples in the Engine lists. For those, the page links to EDHREC.
- Suggestions judge each card on its own. Colour fixing and the mana base belong to another system, so lands are ranked by theme like any other card.

**Tokens given away do not count.** "Its controller creates a 1/1" makes no token for the deck, so removal such as Beast Within is no longer a token maker (`own_only` in `config/rules/keywords.yaml`). "Each player" and "target player" still count, and so do cards people tagged on Scryfall as repeatable token makers.

**Known limit:** a payoff tag does not say what it needs. "Whenever a Dragon enters" counts as a payoff for any creatures entering, so a few suggestions miss the point.

## Cuts and the before-and-after comparison

**Decided (Donovan, Dec 26, 2026):** recommended cards and cards to cut are two separate lists. A recommended card does not come with a card to cut. This differs from the v5 mockup, which shows swaps.

**Cards to cut** (`analysis/cuts.py`, `cuts` in the suggestions response): up to 10 deck cards, least useful first, each with a reason. A card is worth keeping for:

- the main and smaller themes it supports, and its popularity, as for a suggestion
- doing a job, such as ramp or removal: worth more when few cards in the deck do it, less when many do
- how well it works with the rest of the deck (its synergy score) and with the commander

A card on the oversupplied side of a gap is easier to cut, in proportion to the size of the gap. One on the short side is always much harder to cut, since the page asks for more of them. Only a big gap is given as a reason. With a target bracket, cards that push the deck above it come first. The commander, lands and parts of a complete combo are never listed, and cutting the whole list keeps ramp, card draw and removal at their health minimums.

**Before and after** (`analysis/what_if.py`, `POST /analysis/{deck_version_id}/what-if`): takes any cards to add and any to cut, in any numbers, and returns bracket, Game Changers, power, synergy, health checks and themes for both. Nothing is stored and no AI is called. Synergy uses the scale of the deck as it is; on its own scale, adding one very strong card would lower the average. An added card that the AI has never looked at has only its rule and Scryfall tags, so its synergy can come out a little low.

**Check:** `scripts/check-suggestions` also slips 25 random cards into each stored deck, one at a time, and shows where they land in the cut order. 50% would be chance.

## Suggestions page

Built Dec 26, 2026: a Suggestions tab on every deck (`services/web-app/src/components/suggestions`), served by `GET /decks/{id}/suggestions` and `POST /decks/{id}/what-if` on the hub, which add the deck's saved intent and settings.

- **Cards to add** and **Cards to cut** are separate lists. Cards to add can be shown by engine gap or by category. A gap's heading says what to add; the wording is `gap_words` in `config/rules/suggestions.yaml`, so changing it does not analyse the decks again.
- Any card can go on the **trial list**, which shows the deck now and after. The user can also cut a deck card that is not listed. The trial is kept in the browser, per deck.
- **Copy the changes** copies an Add list and a Cut list as text. The app changes nothing.
- EDHREC is only a link to the commander's page.
- The engine picks every card. The AI is only called by the button in the next section.

## AI explanations

Built Dec 26, 2026 (step 5). Each suggested card and each cut has an **Explain with AI** button. It asks for one or two sentences on that card in this deck, shown under the engine's own reason.

- **Only on request.** Opening the page reads stored answers and sends nothing to the AI.
- **One daily limit for everyone:** `suggestion_reasons.daily_limit` in `config/rules/llm.yaml`, 50 to start with, counted per UTC day. It counts AI calls, so a retry after a bad answer uses one too, and deleting a deck does not reset it. Changing it needs a restart of `ai-gateway-service`.
- **Stored per decklist** in `llm.suggestion_reasons`, so asking again is free until the deck changes. Everyone sees the same answer.
- **It explains, never picks.** The hub refuses a card that is not on the deck's lists now. The AI gets the engine's reasons, the card's text and up to 12 related deck cards. An answer naming a card outside the deck and the suggestions is refused and asked again, up to three tries. Only names of two or more words are checked, since one-word names are often ordinary words.
- **It uses the summary model.** In a trial on six cards, the cheaper card model misread costs and what an ability can do; the summary model did not.
- With the AI off or unreachable, the page looks and works as before.

An answer can still be wrong, so it is labelled AI and the engine's reason always stays.

## Build order

| Step | What | Done when | Effort |
| --- | --- | --- | --- |
| 1 (built) | Engine gaps, search and ranking in `deck-analysis-service`, plus a command for the hidden-card test | Each suggestion is legal, in colour, and names its gap | M |
| 2 (built) | Cuts and what-if: analyse a changed list without saving it | Bracket, power and synergy show before and after | M |
| 3 (built) | Suggestions page: cards to add, a separate cut list, trial list with before and after, "Copy the changes" | Works fully with AI switched off | M |
| 4 (dropped) | EDHREC list | Not being built, see above | - |
| 5 (built) | AI writes a clearer reason per suggested card or cut, on a button press, with a daily limit | It can only name cards already suggested or in the deck | S |
| 6 (built) | Chat | See [mvp4-chat-plan.md](mvp4-chat-plan.md) | L |

The page never edits a saved deck or Archidekt. Prices are approximate US dollars from the Scryfall data.

Dropped from the earlier draft: separate lists for finishing combos, reaching a bracket, and filling ramp, draw or removal. They can come back later if missed.
