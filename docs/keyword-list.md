# Keyword list (MVP2, active)

70 keywords and 93 synergy pairs. File: `rules/keywords.yaml` (v2, 2026-12-11; v1 with 57 keywords was active from 2026-12-10). The old 14-keyword placeholder is kept for tests in `fixtures/rules/keywords-placeholder.yaml`.

Built from the Scryfall Oracle Tags most used on Commander-legal cards (checked against your loaded card data) and the common EDHREC themes. **Theme** keywords can become a deck's themes; **support** keywords (ramp, draw, removal...) are counted and shown but never a theme. Detection is by Oracle text patterns, Scryfall tags and card type, so every Instant counts as a spell and every Equipment as Voltron gear.

**New in v2:** 13 keywords for Tagger families the list lacked: Untappers, Tap abilities, Tap down, Tap your team (convoke, improvise), Opponent discard, Clones, Bounce your own, Creature enters payoff, Cast from exile, Goad, Burn and pings, Doublers and Energy, with 23 new pairs. Every keyword also has an **Enablers** and a **Payoffs** line, which the keyword info popup shows.

On your Spicy Lobster deck v2 adds Tap abilities (10 cards, fed by Tezzeret, Cruel Captain and Thousand-Year Elixir) and Burn and pings (4) as themes, raises synergy links from 1,647 to 1,719, and Weftstalker Ardent now gets a keyword. Its biggest groups are still Artifacts (29), Artifact payoff (20), Lifegain (15) and Instants and sorceries (12).

Creature-type (tribal) themes are not in this list: they are made per deck from the `typal-` Oracle Tags (`analysis/typal.py`, settings in `config/rules/themes.yaml`).


## Sacrifice and death

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Sac outlet | SO | Theme | Lets you sacrifice permanents on demand, as a cost or an ability. | Cards that let you sacrifice things whenever you like, such as Viscera Seer or Ashnod's Altar. | Nothing extra; the outlet is the engine piece that turns on sacrifice and death payoffs. | Clues, Creature tokens, Death trigger, Dies for value, Food, Reanimation, Recursion, Sacrifice payoff, Theft, Treasure |
| Sacrifice payoff | ST | Theme | Rewards you whenever a permanent is sacrificed. | Sac outlets and anything that sacrifices permanents feed it. | Cards that trigger when you sacrifice something, such as Mazirek or Korvold. | Clues, Creature tokens, Food, Land sacrifice, Sac outlet, Treasure |
| Death trigger | DT | Theme | Triggers when other creatures die (Aristocrats payoffs such as Blood Artist). | Sac outlets, board wipes and cheap creatures or tokens that die. | Cards that trigger when other creatures die, such as Blood Artist or Zulaport Cutthroat. | -1/-1 counters, Board wipe, Creature tokens, Dies for value, Drain, Sac outlet |
| Dies for value | DV | Theme | Leaves something behind when it dies, so it is good sacrifice fodder. | Creatures that leave value behind when they die, such as Solemn Simulacrum or Kokusho. | Sac outlets and death payoffs make these better. | Death trigger, Sac outlet |
| Drain | DR | Theme | Makes opponents lose life outside of combat, the usual Aristocrats finisher. | Death triggers, lifegain and repeated events that set off the drain. | Cards that make opponents lose life, such as Zulaport Cutthroat or Exquisite Blood. | Death trigger, Lifegain |

## Tokens

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Creature tokens | CT | Theme | Creates creature tokens. | Cards that create creature tokens, such as Bitterblossom or Avenger of Zendikar. | Token payoffs, anthems, sac outlets and attack triggers use the bodies. | +1/+1 counters, Attack triggers, Creature enters payoff, Death trigger, Doublers, Sac outlet, Sacrifice payoff, Tap your team, Token payoff, Vehicles |
| Token payoff | TP | Theme | Gets better with many tokens or creatures (anthems, "whenever a token enters"). | Anything that makes tokens: creatures, Treasure, Food, Clues. | Cards that get better with many tokens, such as Intangible Virtue or Divine Visitation. | Artifact tokens, Clues, Creature tokens, Food, Treasure |
| Treasure | TR | Theme | Makes or uses Treasure tokens. | Cards that make Treasure, such as Dockside Extortionist or Smothering Tithe. | Cards that reward Treasure or artifacts, and sacrifice payoffs. | Artifact payoff, Doublers, Sac outlet, Sacrifice payoff, Token payoff |
| Food | FD | Theme | Makes or uses Food tokens. | Cards that make Food, such as Gilded Goose or Tireless Provisioner. | Cards that reward Food, artifacts, lifegain or sacrifice. | Artifact payoff, Lifegain, Sac outlet, Sacrifice payoff, Token payoff |
| Clues | CL | Theme | Makes Clue tokens or rewards you for investigating. | Cards that make Clues or investigate, such as Tireless Tracker. | Cards that reward Clues, artifacts or sacrifice. | Artifact payoff, Sac outlet, Sacrifice payoff, Token payoff |
| Artifact tokens | AT | Theme | Creates artifact tokens other than Treasure, Food and Clues. | Cards that make other artifact tokens, such as Servos, Thopters or Powerstones. | Artifact and token payoffs. | Artifact payoff, Tap your team, Token payoff |

## Counters

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| +1/+1 counters | PC | Theme | Puts +1/+1 counters on creatures. | Cards that put +1/+1 counters on creatures, such as Cathars' Crusade. | Counter payoffs, proliferate and doublers grow them further. | Counters payoff, Creature tokens, Doublers, Proliferate |
| Counters payoff | CP | Theme | Rewards creatures with counters, or counters being placed. | +1/+1 and -1/-1 counter makers feed it. | Cards that reward counters, such as Hardened Scales or The Ozolith. | +1/+1 counters, -1/-1 counters |
| Proliferate | PF | Theme | Adds more of each kind of counter already there. | Any card that puts counters on permanents or players. | Proliferate cards, such as Atraxa or Evolution Sage, add one more of each counter. | +1/+1 counters, -1/-1 counters, Planeswalkers, Poison and infect |
| -1/-1 counters | MC | Theme | Puts -1/-1 counters on creatures. | Cards that put -1/-1 counters on creatures, such as Hapatra or Black Sun's Zenith. | Counter payoffs, proliferate and death triggers. | Counters payoff, Death trigger, Proliferate |
| Doublers | DB | Theme | Doubles tokens, counters or triggers (Doubling Season, Panharmonicon). | Token makers, counter makers and enter abilities to double. | Cards that double tokens, counters or triggers, such as Doubling Season or Panharmonicon. | +1/+1 counters, Creature tokens, Enters for value, Planeswalkers, Treasure |
| Energy | EG | Theme | Gets energy counters ({E}) and spends them. | Cards that give you energy, such as Harnessed Lightning or Aether Hub. | Cards that spend energy, such as Aetherworks Marvel or Satya. | Energy |

## Graveyard

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Self-mill | SM | Theme | Puts cards from your library into your graveyard. | Cards that put your own library into your graveyard, such as Stitcher's Supplier. | Graveyard payoffs, reanimation and recursion use what was milled. | Graveyard payoff, Mill opponents, Reanimation, Recursion |
| Graveyard payoff | GP | Theme | Gets better with cards in your graveyard (threshold, delirium, undergrowth). | Self-mill and discard fill the graveyard. | Cards that get better with a full graveyard, such as Tarmogoyf or Splinterfright. | Discard and madness, Self-mill |
| Reanimation | RN | Theme | Returns creatures from a graveyard to the battlefield. | Self-mill, discard and sac outlets put creatures in the graveyard. | Cards that return creatures to the battlefield, such as Animate Dead or Reanimate. | Creature enters payoff, Discard and madness, Enters for value, Sac outlet, Self-mill |
| Recursion | RC | Theme | Returns itself or other cards from the graveyard, or lets you cast them from there. | Cards that come back or bring others back, such as Eternal Witness or flashback spells. | Cards that reward cards leaving your graveyard or being cast from it, such as Syr Konrad or River Kelpie. | Instants and sorceries, Recursion, Sac outlet, Self-mill |

## Spells

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Instants and sorceries | IS | Theme | Instant and sorcery spells, the fuel for spellslinger decks. | Every instant and sorcery counts as fuel. | Spellslinger payoffs, spell copies and cost reducers. | Cost reduction, Recursion, Spell copy, Spellslinger payoff |
| Spellslinger payoff | SP | Theme | Triggers when you cast instants and sorceries (magecraft, prowess). | Instants and sorceries cast the trigger. | Cards that trigger on casting instants and sorceries, such as Young Pyromancer. | Instants and sorceries |
| Spell copy | SC | Theme | Copies spells. | Cards that copy spells, such as Twincast or Double Vision. | Cards that reward copying spells, such as Archmage Emeritus or Twinning Staff. | Instants and sorceries, Spell copy |
| Cost reduction | CR | Support | Makes your spells cheaper to cast. | Cards that make spells cheaper, such as Baral or Goblin Electromancer. | Instants and sorceries that you cast more of. | Instants and sorceries |
| Cast from exile | IX | Theme | Exiles cards to play them later (impulse draw, foretell, adventures), or rewards casting from exile. | Cards that exile cards for you to play later, such as Light Up the Stage or Jeska's Will. | Cards that reward casting from exile, such as Prosper, Tome-Bound. | Cast from exile |

## Permanent types

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Artifacts | AR | Theme | Artifact permanents (counted for artifact payoffs). | Every artifact counts. | Artifact payoffs, such as Urza or Jhoira. | Artifact payoff |
| Artifact payoff | AP | Theme | Gets better with artifacts, or when artifacts enter or leave. | Artifacts and artifact tokens. | Cards that reward artifacts, such as Emry or Padeem. | Artifact tokens, Artifacts, Clues, Food, Treasure |
| Enchantments | EN | Theme | Enchantment permanents (counted for enchantress payoffs). | Every enchantment counts. | Enchantress payoffs, such as Argothian Enchantress. | Enchantress payoff |
| Enchantress payoff | EP | Theme | Rewards casting enchantments or having them (constellation, enchantress). | Enchantments, especially cheap ones and Auras. | Cards that reward enchantments, such as Sythis or Sanctum Weaver. | Enchantments |
| Equipment and Auras | EQ | Theme | Equipment and Auras that make one creature bigger (Voltron). | Equipment and Auras that pump or protect one creature. | Voltron payoffs and evasion help that creature connect. | Evasion, Voltron payoff |
| Voltron payoff | VP | Theme | Rewards equipped or enchanted creatures. | Equipment and Auras. | Cards that reward equipped or enchanted creatures, such as Sram or Puresteel Paladin. | Equipment and Auras |
| Planeswalkers | PW | Theme | Planeswalkers and cards that support them (Superfriends). | Planeswalkers and the cards that protect or pump them. | Other planeswalkers, proliferate and doublers. | Doublers, Planeswalkers, Proliferate |
| Vehicles | VH | Theme | Vehicles and the cards that crew or reward them. | Vehicles, and creatures or tokens to crew them. | Cards that reward Vehicles, such as Depala. | Creature tokens |
| Legends matter | LM | Theme | Rewards casting or controlling legendary permanents (historic). | Legendary permanents. | Cards that reward legends or historic spells, such as Jhoira or Kethis. | Legends matter |

## Lands

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Landfall | LF | Theme | Triggers whenever a land enters under your control. | Extra land drops, fetch lands and land ramp. | Cards that trigger when a land enters, such as Lotus Cobra or Avenger of Zendikar. | Extra land drops, Land sacrifice |
| Extra land drops | EL | Theme | Lets you play extra lands or put lands onto the battlefield. | Cards that let you play or put extra lands, such as Azusa or Exploration. | Landfall payoffs and land sacrifice. | Land sacrifice, Landfall |
| Land sacrifice | LS | Theme | Sacrifices lands or returns them from the graveyard. | Cards that sacrifice lands or bring them back, such as Crucible of Worlds. | Landfall and sacrifice payoffs. | Extra land drops, Landfall, Sacrifice payoff |

## Life

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Lifegain | LG | Theme | Gains life, or gives creatures lifelink. | Cards that gain life or give lifelink, such as Soul Warden. | Lifegain payoffs, such as Ajani's Pridemate. | Drain, Food, Lifegain payoff |
| Lifegain payoff | LP | Theme | Gets better whenever you gain life. | Lifegain and lifelink cards. | Cards that reward gaining life, such as Ajani's Pridemate or Heliod. | Lifegain |

## Combat

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Attack triggers | AK | Theme | Rewards attacking. | Tokens, haste, evasion and extra combats. | Cards that reward attacking, such as Hellrider or Edric. | Creature tokens, Evasion, Extra combats, Haste, Tap down |
| Extra combats | XC | Theme | Gives additional combat phases. | Cards that add combat phases, such as Aggravated Assault. | Attack triggers and evasive creatures. | Attack triggers, Evasion |
| Evasion | EV | Theme | Makes your creatures hard to block (flying, trample, unblockable, menace for the team). | Cards that make your creatures hard to block, such as Rogue's Passage. | Attack payoffs and Voltron creatures. | Attack triggers, Equipment and Auras, Extra combats |
| Haste | HS | Support | Gives creatures haste. | Cards that give haste, such as Swiftfoot Boots. | Attack payoffs and new creatures that can swing right away. | Attack triggers |

## Blink

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Blink | BK | Theme | Exiles your permanents and returns them, to reuse their enter abilities. | Cards that exile and return your permanents, such as Ephemerate or Brago. | Creatures with enter abilities, and creature enters payoffs. | Creature enters payoff, Enters for value |
| Enters for value | EB | Theme | Creatures with an ability when they enter, so they reward blinking and copying. | Blink, clones, bounce and reanimation repeat the ability. | Creatures with an enter ability, such as Mulldrifter or Eternal Witness. | Blink, Bounce your own, Clones, Doublers, Reanimation |
| Clones | CN | Theme | Enters as a copy of a creature or makes token copies (clones, populate). | Cards that copy creatures, such as Spark Double or Phyrexian Metamorph. | Creatures with enter abilities and creature enters payoffs get a second trigger. | Creature enters payoff, Enters for value |
| Bounce your own | BO | Theme | Returns your own permanents to your hand so you can cast them again for their enter abilities. | Cards that return your own permanents to hand, such as Whitemane Lion or Temur Sabertooth. | Creatures with enter abilities that you get to cast again. | Creature enters payoff, Enters for value |
| Creature enters payoff | CE | Theme | Triggers whenever another creature enters under your control (Impact Tremors, Soul Warden). | Tokens, blink, clones and reanimation all make creatures enter. | Cards that trigger whenever a creature enters, such as Impact Tremors or Purphoros. | Blink, Bounce your own, Clones, Creature tokens, Reanimation |

## Cards in hand

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Wheels | WH | Theme | Makes players discard or shuffle their hands and draw new ones. | Cards that make everyone discard and draw a new hand, such as Wheel of Fortune. | Draw payoffs and opponent-discard payoffs. | Discard and madness, Draw payoff, Opponent discard |
| Draw payoff | DP | Theme | Triggers whenever a card is drawn. | Card draw and wheels. | Cards that trigger on drawing, such as Niv-Mizzet or Smothering Tithe. | Card draw, Group hug, Wheels |
| Discard and madness | DC | Theme | Discards your own cards on purpose, or rewards doing it (loot, madness). | Looting and rummaging, such as Faithless Looting. | Madness cards and cards that reward discarding. | Graveyard payoff, Reanimation, Wheels |
| Opponent discard | HA | Theme | Makes opponents discard cards, or rewards you when they do. | Cards that make opponents discard, such as Thoughtseize, Mind Twist or Liliana of the Veil. | Cards that reward opponents discarding, such as Waste Not or Megrim. | Opponent discard, Wheels |

## Opponents

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Mill opponents | MO | Theme | Puts opponents' cards from library into graveyard. | Cards that mill opponents, such as Bruvac or Phenax. | Self-mill cards that also hit opponents. | Self-mill |
| Theft | TF | Theme | Takes or casts opponents' cards. | Cards that take or cast opponents' cards, such as Threaten or Gonti. | Sac outlets turn stolen creatures into value. | Sac outlet |
| Group hug | GH | Theme | Gives every player resources. | Cards that give every player cards or mana, such as Howling Mine. | Draw payoffs that punish everyone drawing. | Draw payoff |
| Poison and infect | PO | Theme | Wins with poison counters (infect, toxic). | Infect and toxic creatures, such as Blightsteel Colossus. | Proliferate adds more poison. | Proliferate |
| Goad | GD | Theme | Forces opposing creatures to attack someone other than you (goad), or rewards goaded attacks. | Cards that goad or force opposing creatures to attack, such as Disrupt Decorum. | Cards that reward goaded creatures attacking, and other goad cards. | Goad |
| Burn and pings | BU | Theme | Deals direct damage to opponents, often a little at a time, or makes that damage bigger. | Cards that damage each opponent or ping players, such as Guttersnipe or Purphoros. | Damage doublers, such as Fiery Emancipation or Torbran. | Burn and pings |

## Tap and untap

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Untappers | UT | Theme | Untaps your creatures, artifacts or lands so their tap abilities can be used again. | Cards that untap your things, such as Seedborn Muse, Pemmin's Aura or Amulet of Vigor. | Creatures and artifacts with {T} abilities get to use them again. | Tap abilities, Tap your team |
| Tap abilities | TA | Theme | Creatures and artifacts with a {T} ability or a "becomes tapped" trigger, which untappers reuse. | Untappers let these be used more than once a turn. | Creatures and artifacts with a {T} ability, such as Llanowar Elves or Icy Manipulator. | Untappers |
| Tap down | TD | Support | Taps opposing creatures or permanents to clear blockers or stop attackers. | Cards that tap opposing creatures, such as Icy Manipulator or Opposition. | Attack payoffs, since tapped creatures can't block. | Attack triggers |
| Tap your team | TC | Theme | Uses your untapped creatures or artifacts as a resource (convoke, improvise, "tap an untapped creature you control"). | Lots of creatures, tokens and artifacts to tap, plus untappers. | Cards that tap your creatures or artifacts for value, such as Convoke spells or Springleaf Drum. | Artifact tokens, Creature tokens, Untappers |

## Support

| Keyword | Badge | Kind | What it detects | Enablers | Payoffs | Synergy with |
| --- | --- | --- | --- | --- | --- | --- |
| Ramp | RA | Support | Produces extra mana or puts extra lands onto the battlefield. | Mana rocks, dorks and land ramp. | Everything expensive in the deck. | — |
| Card draw | CD | Support | Draws extra cards. | Cards that draw extra cards. | Draw payoffs. | Draw payoff |
| Removal | RM | Support | Removes a single opposing threat. | Single-target removal. | None; it answers threats. | — |
| Board wipe | WP | Theme | Destroys or kills many creatures at once (also fuels death triggers). | Board wipes, such as Wrath of God or Blasphemous Act. | Death triggers. | Death trigger |
| Counterspells | CS | Support | Counters spells. | Counterspells. | None; it protects your plan. | — |
| Protection | PR | Support | Protects your creatures or commander (indestructible, hexproof, shroud). | Cards that give hexproof, indestructible or shroud. | None; it protects your key pieces. | — |
| Tutor | TU | Support | Searches the library for a specific non-land card. | Cards that search for a specific card. | None; it finds your best piece. | — |

## Payoff coverage (checked 2026-12-21)

33 keywords have no payoff pattern and no payoff Oracle Tag (35 until 2026-12-23). The engine can still find a payoff for most of them through a related keyword's payoff side. Names are the ids in `keywords.yaml`.

**Real gaps: none.** The last two were filled on 2026-12-23. Each links payoff to enabler only.

| Keyword | Payoff now detected | Example payoff card |
| --- | --- | --- |
| `recursion` | Cards leaving your graveyard, or being cast or entering from it | Syr Konrad, the Grim |
| `spell_copy` | Copying a spell, including magecraft | Archmage Emeritus |

A test in `test_live_rules.py` fails when a keyword has a side that neither it nor a related keyword detects.

**Covered by a related keyword's payoff (22).**

| Keyword | Payoff side comes from |
| --- | --- |
| `artifact_tokens` | `token_payoff`, `artifact_payoff`, `tap_fuel` |
| `artifacts` | `artifact_payoff` |
| `clone` | `etb_value`, `creaturefall` |
| `creature_tokens` | `sac_trigger`, `dies_trigger`, `token_payoff`, `vehicles`, `attack_payoff`, `tap_fuel`, `creaturefall`, `doublers` |
| `death_value` | `dies_trigger` |
| `enchantments` | `enchantment_payoff` |
| `equipment_auras` | `voltron_payoff` |
| `extra_combat` | `attack_payoff` |
| `extra_lands` | `landfall` |
| `flicker` | `etb_value`, `creaturefall` |
| `group_hug` | `draw_payoff` |
| `land_sacrifice` | `landfall`, `sac_trigger` |
| `lifegain` | `drain`, `food`, `lifegain_payoff` |
| `p1p1_counters` | `counters_payoff`, `doublers` |
| `proliferate` | `m1m1_counters`, `planeswalkers`, `poison` |
| `reanimation` | `discard`, `etb_value`, `creaturefall` |
| `sac_outlet` | `dies_trigger`, `treasure`, `food`, `clue`, `sac_trigger`, `theft` |
| `self_bounce` | `etb_value`, `creaturefall` |
| `self_mill` | `graveyard_payoff`, `mill_opponents` |
| `spells` | `spellslinger` |
| `untap` | `tap_ability`, `tap_fuel` |
| `wheel` | `draw_payoff`, `discard`, `hand_attack` |

**No payoff needed (11).** Support keywords, or ones that are only ever enablers: `cost_reduction`, `counterspell`, `draw`, `evasion`, `haste`, `protection`, `ramp`, `removal`, `tapper`, `tutor`, `wipe`.
