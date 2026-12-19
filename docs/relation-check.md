# Keyword relations checked against Commander Spellbook combos

133,622 combos give 146,038 different card pairs. The app has 93 relations. Nothing has been changed: `config/rules/keywords.yaml` changes only for the rows you approve.

"Times chance" is how much more often two combo partners hold the two keywords than random pairing would give: 6x means six times as often, and 1x means no more than luck. Combos are mostly infinite loops, so they say little about value synergies such as lifegain or go-wide payoffs. A relation with no support here is therefore listed but not proposed for removal.

## A. Proposed new relations (3)

Engine keywords, at least 200 card pairs, at 4x chance or more.

| # | Keywords | Card pairs | Times chance | Proposed weight | Example |
| --- | --- | --- | --- | --- | --- |
| A1 | Doublers + Energy | 231 | 6.0x | 2 | Nissa, Worldsoul Speaker with Roaming Throne |
| A2 | Discard and madness + Draw payoff | 329 | 4.3x | 2 | Toluz, Clever Conductor with Starving Revenant |
| A3 | Landfall + Landfall | 330 | 4.2x | 2 | Saurian Explorer with Tiller Engine |

## B. Proposed higher weights (15)

| # | Keywords | Weight now | Proposed | Card pairs | Times chance |
| --- | --- | --- | --- | --- | --- |
| B1 | Food + Sac outlet | 1 | 2 | 689 | 1.6x |
| B2 | Clues + Sac outlet | 1 | 2 | 385 | 1.7x |
| B3 | Food + Sacrifice payoff | 1 | 2 | 61 | 2.9x |
| B4 | Clues + Sacrifice payoff | 1 | 2 | 23 | 2.1x |
| B5 | Instants and sorceries + Spell copy | 2 | 3 | 1,577 | 7.5x |
| B6 | Instants and sorceries + Recursion | 1 | 2 | 2,293 | 2.4x |
| B7 | Planeswalkers + Planeswalkers | 1 | 3 | 349 | 4.1x |
| B8 | Legends matter + Legends matter | 1 | 2 | 29 | 2.5x |
| B9 | Extra land drops + Land sacrifice | 1 | 3 | 457 | 4.2x |
| B10 | Attack triggers + Haste | 1 | 2 | 1,506 | 2.0x |
| B11 | Mill opponents + Self-mill | 1 | 2 | 29 | 2.0x |
| B12 | Draw payoff + Group hug | 1 | 2 | 66 | 1.9x |
| B13 | Cast from exile + Cast from exile | 1 | 3 | 150 | 4.0x |
| B14 | Burn and pings + Burn and pings | 1 | 2 | 252 | 1.6x |
| B15 | Energy + Energy | 2 | 3 | 71 | 29.0x |

## C. Relations the combos don't support (14, no change proposed)

| Keywords | Weight | Card pairs | Times chance |
| --- | --- | --- | --- |
| Creature tokens + Sacrifice payoff | 2 | 292 | 1.0x |
| Artifact payoff + Treasure | 2 | 626 | 1.0x |
| Poison and infect + Proliferate | 3 | 14 | 3.6x |
| +1/+1 counters + Creature tokens | 1 | 5,372 | 1.0x |
| Recursion + Self-mill | 2 | 400 | 1.0x |
| Discard and madness + Reanimation | 3 | 220 | 0.7x |
| Cost reduction + Instants and sorceries | 2 | 345 | 1.0x |
| Enters for value + Reanimation | 2 | 40 | 1.0x |
| Discard and madness + Wheels | 2 | 18 | 2.0x |
| Attack triggers + Tap down | 1 | 204 | 0.8x |
| Opponent discard + Opponent discard | 1 | 5 | 3.7x |
| Opponent discard + Wheels | 1 | 4 | 4.0x |
| Clones + Creature enters payoff | 2 | 693 | 0.8x |
| Goad + Goad | 1 | 0 | 0.0x |
