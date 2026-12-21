> Exported from Claude artifact: https://claude.ai/artifact/4LqPhNzCu6cwtdsVmi6Bb2
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# Deck types and theme scoring

Drafted Dec 19, 2026; approved and built Dec 20, 2026 (`config/rules/themes.yaml`, `analysis/deck_themes.py`, the theme strip on the Deck page).

Each card adds points to the themes its keywords belong to, and a deck shows each theme as a percentage of all its theme points. There is no minimum card count. To change the mapping, edit `config/rules/themes.yaml`; saved decks refresh because the file is part of the analysis version.

## How the score works

- A nonland card scores 3 for a theme it pays off, 2 for one it enables, and 1 if only its card type puts it there.
- A card counts once per theme, at its highest score, and can count for several themes.
- A card that both enables and pays off a theme pays itself off: it scores its higher role plus a quarter of the other (`self_payoff_share` 0.25).
- The commander’s points count double (`commander_multiplier` 2).
- A creature type is a theme only when at least half the deck’s creatures share it.
- A theme’s percentage is its points divided by the points of all themes, so the themes add up to 100%.
- Ramp, card draw, removal, counterspells, protection, tutors, cost reduction, haste, evasion and doublers belong to no theme.

Your saved decks on Dec 19, before self-payoff discounting and the payoff fixes, top four themes:

| Deck | Themes |
| --- | --- |
| Tasha Happy Gaming | Theft 17%, Spellslinger 14%, Cast from exile 13%, Mill 8% |
| Smiling Flood | +1/+1 counters 29%, Tap and untap 13%, Tokens 10%, Spellslinger 7% |
| Counter Intelligence++ Proliferate | Artifacts 30%, Tap and untap 19%, +1/+1 counters 16%, Spellslinger 8% |
| Spicy Lobster | Artifacts 26%, Aristocrats 12%, Lifegain 10%, Tap and untap 10% |

## Keyword to theme mapping

Theme names follow [EDHREC’s theme tags](https://edhrec.com/tags/themes) where one fits. That page would not load for me, so check the names against it.

| Theme | Keywords that add to it |
| --- | --- |
| Tokens and creatures entering | Creature tokens, Token payoff, Creature enters payoff |
| +1/+1 counters | +1/+1 counters, Counters payoff |
| -1/-1 counters | -1/-1 counters |
| Proliferate | Proliferate |
| Aristocrats | Sac outlet, Sacrifice payoff, Death trigger, Dies for value |
| Reanimator | Reanimation |
| Graveyard | Self-mill, Graveyard payoff, Recursion |
| Spellslinger | Instants and sorceries, Spellslinger payoff, Spell copy |
| Artifacts | Artifacts, Artifact payoff, Artifact tokens |
| Treasure | Treasure |
| Food | Food |
| Clues | Clues |
| Enchantress | Enchantments, Enchantress payoff |
| Voltron | Equipment and Auras, Voltron payoff |
| Vehicles | Vehicles |
| Superfriends | Planeswalkers |
| Legends matter | Legends matter |
| Landfall | Landfall, Extra land drops, Land sacrifice |
| Lifegain | Lifegain, Lifegain payoff |
| Lifedrain | Drain |
| Burn | Burn and pings |
| Aggro | Attack triggers, Extra combats |
| Blink | Blink, Enters for value, Bounce your own |
| Wheels and draw payoffs | Wheels, Draw payoff |
| Discard | Discard and madness, Opponent discard |
| Mill | Mill opponents |
| Theft | Theft |
| Cast from exile | Cast from exile |
| Group hug | Group hug |
| Forced combat | Goad |
| Infect | Poison and infect |
| Clones | Clones |
| Energy | Energy |
| Tap and untap | Tap abilities, Untappers, Tap your team |
| Typal (one per creature type) | Made per deck by creature type synergy (F8) |
| AI-made (one per keyword) | Each accepted AI-made keyword adds its own theme (F7) |

## Left out, and open questions

I left out Big mana, Control, Stax, Pillowfort, Toolbox, Chaos, X spells, Commander matters and cEDH. The current keywords cannot detect them reliably.

- [x] Are the scores of 3, 2 and 1 right? Approved.
- [x] Should the commander’s themes score double? Yes, decided 2026-12-21.
- [x] Does Tap and untap score too high? Left as it is: no special cases for single themes.
- [ ] Should any left-out type be added, even if that means new keywords?
