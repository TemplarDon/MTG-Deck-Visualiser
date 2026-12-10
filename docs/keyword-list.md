# Keyword list (MVP2, active)

57 keywords and 70 synergy pairs. File: `rules/keywords.yaml` (active since 2026-12-10). The old 14-keyword placeholder is kept for tests in `fixtures/rules/keywords-placeholder.yaml`.

Built from the Scryfall Oracle Tags most used on Commander-legal cards (checked against your loaded card data) and the common EDHREC themes. **Theme** keywords can become a deck's themes; **support** keywords (ramp, draw, removal...) are counted and shown but never a theme. Detection is by Oracle text patterns, Scryfall tags and (new) card type, so every Instant counts as a spell and every Equipment as Voltron gear.

Tested on your Spicy Lobster deck: every nonland card but one (Weftstalker Ardent) gets at least one keyword, and its biggest groups come out as Artifacts (29), Artifact payoff (19), Lifegain (15) and Instants and sorceries (12).

What to look for: keywords you'd remove, rename or split, pairs that shouldn't count as synergy, and themes you build around that are missing. Not covered on purpose: creature-type (tribal) themes, which need one keyword per creature type; say if you want them.


## Sacrifice and death

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Sac outlet | SO | Theme | Lets you sacrifice permanents on demand, as a cost or an ability. | Clues, Creature tokens, Death trigger, Dies for value, Food, Reanimation, Recursion, Sacrifice payoff, Theft, Treasure |
| Sacrifice payoff | ST | Theme | Rewards you whenever a permanent is sacrificed. | Clues, Creature tokens, Food, Land sacrifice, Sac outlet, Treasure |
| Death trigger | DT | Theme | Triggers when other creatures die (Aristocrats payoffs such as Blood Artist). | -1/-1 counters, Board wipe, Creature tokens, Dies for value, Drain, Sac outlet |
| Dies for value | DV | Theme | Leaves something behind when it dies, so it is good sacrifice fodder. | Death trigger, Sac outlet |
| Drain | DR | Theme | Makes opponents lose life outside of combat, the usual Aristocrats finisher. | Death trigger, Lifegain |

## Tokens

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Creature tokens | CT | Theme | Creates creature tokens. | +1/+1 counters, Attack triggers, Death trigger, Sac outlet, Sacrifice payoff, Token payoff, Vehicles |
| Token payoff | TP | Theme | Gets better with many tokens or creatures (anthems, "whenever a token enters"). | Artifact tokens, Clues, Creature tokens, Food, Treasure |
| Treasure | TR | Theme | Makes or uses Treasure tokens. | Artifact payoff, Sac outlet, Sacrifice payoff, Token payoff |
| Food | FD | Theme | Makes or uses Food tokens. | Artifact payoff, Lifegain, Sac outlet, Sacrifice payoff, Token payoff |
| Clues | CL | Theme | Makes Clue tokens or rewards you for investigating. | Artifact payoff, Sac outlet, Sacrifice payoff, Token payoff |
| Artifact tokens | AT | Theme | Creates artifact tokens other than Treasure, Food and Clues. | Artifact payoff, Token payoff |

## Counters

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| +1/+1 counters | PC | Theme | Puts +1/+1 counters on creatures. | Counters payoff, Creature tokens, Proliferate |
| Counters payoff | CP | Theme | Rewards creatures with counters, or counters being placed. | +1/+1 counters, -1/-1 counters |
| Proliferate | PF | Theme | Adds more of each kind of counter already there. | +1/+1 counters, -1/-1 counters, Planeswalkers, Poison and infect |
| -1/-1 counters | MC | Theme | Puts -1/-1 counters on creatures. | Counters payoff, Death trigger, Proliferate |

## Graveyard

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Self-mill | SM | Theme | Puts cards from your library into your graveyard. | Graveyard payoff, Mill opponents, Reanimation, Recursion |
| Graveyard payoff | GP | Theme | Gets better with cards in your graveyard (threshold, delirium, undergrowth). | Discard and madness, Self-mill |
| Reanimation | RN | Theme | Returns creatures from a graveyard to the battlefield. | Discard and madness, Enters for value, Sac outlet, Self-mill |
| Recursion | RC | Theme | Returns itself or other cards from the graveyard, or lets you cast them from there. | Instants and sorceries, Sac outlet, Self-mill |

## Spells

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Instants and sorceries | IS | Theme | Instant and sorcery spells, the fuel for spellslinger decks. | Cost reduction, Recursion, Spell copy, Spellslinger payoff |
| Spellslinger payoff | SP | Theme | Triggers when you cast instants and sorceries (magecraft, prowess). | Instants and sorceries |
| Spell copy | SC | Theme | Copies spells. | Instants and sorceries |
| Cost reduction | CR | Support | Makes your spells cheaper to cast. | Instants and sorceries |

## Permanent types

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Artifacts | AR | Theme | Artifact permanents (counted for artifact payoffs). | Artifact payoff |
| Artifact payoff | AP | Theme | Gets better with artifacts, or when artifacts enter or leave. | Artifact tokens, Artifacts, Clues, Food, Treasure |
| Enchantments | EN | Theme | Enchantment permanents (counted for enchantress payoffs). | Enchantress payoff |
| Enchantress payoff | EP | Theme | Rewards casting enchantments or having them (constellation, enchantress). | Enchantments |
| Equipment and Auras | EQ | Theme | Equipment and Auras that make one creature bigger (Voltron). | Evasion, Voltron payoff |
| Voltron payoff | VP | Theme | Rewards equipped or enchanted creatures. | Equipment and Auras |
| Planeswalkers | PW | Theme | Planeswalkers and cards that support them (Superfriends). | Planeswalkers, Proliferate |
| Vehicles | VH | Theme | Vehicles and the cards that crew or reward them. | Creature tokens |
| Legends matter | LM | Theme | Rewards casting or controlling legendary permanents (historic). | Legends matter |

## Lands

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Landfall | LF | Theme | Triggers whenever a land enters under your control. | Extra land drops, Land sacrifice |
| Extra land drops | EL | Theme | Lets you play extra lands or put lands onto the battlefield. | Land sacrifice, Landfall |
| Land sacrifice | LS | Theme | Sacrifices lands or returns them from the graveyard. | Extra land drops, Landfall, Sacrifice payoff |

## Life

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Lifegain | LG | Theme | Gains life, or gives creatures lifelink. | Drain, Food, Lifegain payoff |
| Lifegain payoff | LP | Theme | Gets better whenever you gain life. | Lifegain |

## Combat

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Attack triggers | AK | Theme | Rewards attacking. | Creature tokens, Evasion, Extra combats, Haste |
| Extra combats | XC | Theme | Gives additional combat phases. | Attack triggers, Evasion |
| Evasion | EV | Theme | Makes your creatures hard to block (flying, trample, unblockable, menace for the team). | Attack triggers, Equipment and Auras, Extra combats |
| Haste | HS | Support | Gives creatures haste. | Attack triggers |

## Blink

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Blink | BK | Theme | Exiles your permanents and returns them, to reuse their enter abilities. | Enters for value |
| Enters for value | EB | Theme | Creatures with an ability when they enter, so they reward blinking and copying. | Blink, Reanimation |

## Cards in hand

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Wheels | WH | Theme | Makes players discard or shuffle their hands and draw new ones. | Discard and madness, Draw payoff |
| Draw payoff | DP | Theme | Triggers whenever a card is drawn. | Card draw, Group hug, Wheels |
| Discard and madness | DC | Theme | Discards your own cards on purpose, or rewards doing it (loot, madness). | Graveyard payoff, Reanimation, Wheels |

## Opponents

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Mill opponents | MO | Theme | Puts opponents' cards from library into graveyard. | Self-mill |
| Theft | TF | Theme | Takes or casts opponents' cards. | Sac outlet |
| Group hug | GH | Theme | Gives every player resources. | Draw payoff |
| Poison and infect | PO | Theme | Wins with poison counters (infect, toxic). | Proliferate |

## Support

| Keyword | Badge | Kind | What it detects | Synergy with |
| --- | --- | --- | --- | --- |
| Ramp | RA | Support | Produces extra mana or puts extra lands onto the battlefield. | — |
| Card draw | CD | Support | Draws extra cards. | Draw payoff |
| Removal | RM | Support | Removes a single opposing threat. | — |
| Board wipe | WP | Theme | Destroys or kills many creatures at once (also fuels death triggers). | Death trigger |
| Counterspells | CS | Support | Counters spells. | — |
| Protection | PR | Support | Protects your creatures or commander (indestructible, hexproof, shroud). | — |
| Tutor | TU | Support | Searches the library for a specific non-land card. | — |
