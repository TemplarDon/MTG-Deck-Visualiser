> Exported from Claude artifact: https://claude.ai/artifact/95z4ghPeiJvWg98W9Rbjpm
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# How the analysis engine works

The analysis engine turns one deck version into a stored result: tags, synergy links and strengths, themes, health checks, Commander Bracket and power score. It uses rules only. The AI can add tags and remove tags that the rules guessed, but never a tag backed by an Oracle Tag. The AI can also propose new keywords (at most three per decklist). Code checks each one, accepted ones are applied to every deck without approval and labelled AI in the app, and all proposals are kept in llm.tag\_proposals. The engine itself calls no AI. Written from the code in `services/deck-analysis-service/analysis/` on `main`, as of 2026-12-19.

## Primary goals of the AI sensemaking

These are the goals the AI’s reading of a deck should meet. The second column is what exists today.

| Goal | Today |
| --- | --- |
| Identify the theme of the deck | Rules count themes from tags; the AI summary describes how they fit |
| Identify the core cards or pieces of each tag and type | Rules mark core and bridge cards per theme, without judging importance |
| Identify the deck’s strengths and weaknesses | The AI summary lists three weak spots, with no strengths section |
| Identify the links and synergy, and how cohesive the deck is | Rules score links and pairs; nothing measures cohesion |
| Identify improvements or card suggestions (MVP5) | Not built |
| Write a summary for the user to read | The AI summary does this |

## The flow, one deck

1. **Baseline tags exist already.** Before any deck is analysed, every card in the database has tags in `analysis.card_mechanics`. `tagging.rebuild()` writes them from `keywords.yaml` and the Scryfall Oracle Tags. They are rebuilt on startup or on the first analysis after the keywords file or the tagging code changed (`ensure_tags`), and after each card data refresh.
2. **The hub sends a request.** `POST /analyse` carries the deck version id, each card as (oracle id, quantity, board), the owner’s intent answers and the settings.
3. **Load the cards** (`cards.py`). Each card gets its data, its baseline tags, and the AI’s answers merged in. It also gets its bracket signals (extra turn, mass land denial).
4. **Find combos** (`service.matched_combos`). A Commander Spellbook combo counts when every card in it is in the deck.
5. **Build links** (`synergy.edges`). Two cards link when one holds keyword *a*, the other holds keyword *b*, and (*a*, *b*) is a relation in the rules.
6. **Score each link and pair** (`strength.annotate`). Gives every edge a strength 1 to 100, a direction and a combo flag.
7. **Count links and score cards** (`synergy.link_counts`, `synergy.scores`). Each card gets a 0 to 100 score.
8. **Estimate the bracket** (`bracket.estimate`), then **the power score** (`power.score`), which depends on the bracket.
9. **Derive the views**: stats, the keyword map, themes and health checks.
10. **Store and return** the result in `analysis.deck_analysis`, replacing the old one for that deck version, with the analysis version it was made under.

Later reads return the stored result while it is still current (see below). The Focus graph is computed from the stored edges on demand, not from the database.

## What goes in

| Input | From | Used for |
| --- | --- | --- |
| Card data (text, type line, mana value, colour identity, Game Changer flag, legality) | `card.cards`, Scryfall | Tagging, cost, bracket, health |
| Scryfall Oracle Tags | `card.card_oracle_tags` | Tagging and bracket signals |
| Commander Spellbook combos | `card.combos` | Combo strength 100, bracket, power |
| AI card answers | `llm.card_llm_tags`, only when the text hash and prompt version match | Adding and removing tags |
| Keywords and relations | `config/rules/keywords.yaml` (70 keywords, 93 relations) | Tagging, links, themes, health |
| Power weights | `config/rules/power-weights.yaml` | Power score |
| Limits and thresholds | config/rules/thresholds.yaml | Health, themes, mana base, bracket |
| Engine rules | config/rules/engine.yaml | Engine or one-shot |
| Owner’s intent and settings | Hub (`intent`, `extra_turn_threshold`) | Bracket |

## Stage by stage

### 1. Tagging

A tag is a keyword plus a role (enabler or payoff) plus a source. For each keyword, in rules order:

| Signal | Rule | Source |
| --- | --- | --- |
| Regex | The card’s Oracle text is lower-cased and its own name replaced by `~`. Any enabler pattern gives the enabler role, any payoff pattern the payoff role. | `regex` |
| Oracle Tag | A listed Scryfall tag slug gives the keyword’s configured role. | `oracle_tag` |
| Type line | A listed word in the front-face type line gives the configured role, for example every Instant is a spells enabler. | `type` |
| Exclusion | A word in `exclude_types` blocks the keyword’s Regex and Type line signals on that card. An Oracle Tag match still applies. | none |

When several signals give the same keyword and role, the `oracle_tag` tag is kept.

**AI merge** (`ai_tags.merge`). Effective tags are the baseline, minus the `regex` and `type` tags of every keyword the AI listed under `remove`, plus the (keyword, role) pairs the AI added, each with a reason. Oracle Tag tags are always kept. An added keyword that is not in the rules file is ignored. If the Oracle text changes, the stored AI answer stops matching its hash and is dropped.

### 2. Links

Only deck cards that are not lands count (commander and main board; the maybeboard and sideboard are excluded). Every relation gives one edge per ordered pair of cards that fit it. A relation of a keyword with itself links each pair once. An edge carries the two cards and the two keywords that caused it.

### 3. Strength of a link and a pair

Each edge gets the value below and keeps its figures (the breakdown), which Card insight and Focus show:

```latex
value = \frac{weight}{3} \times fit \times engine_x \times engine_y \times \frac{cost_x + cost_y}{2}
```

| Factor | Value |
| --- | --- |
| Relation weight | 1 to 3 from `keywords.yaml`; 3 is a direct repeatable feed such as sac outlet plus death trigger; missing means 2 |
| Role fit | 1.0 when one card is an enabler and the other a payoff, otherwise 0.6 |
| Engine factor, per card | 1.0 if the card is an engine, 0.35 if it is one-shot |
| Cost factor, per card | 1.0 for the commander and mana value 2 or less, then 0.1 less per mana down to 0.6 |

A pair’s links stack, strongest first, with each next link counting half as much as the one before:

```latex
total = v_1 + \frac{v_2}{2} + \frac{v_3}{4} + \dots \qquad strength = 90\,(1 - e^{-1.6\,total})
```

So one perfect link scores 72 and stacked links climb toward 90. A pair that sits together in a matched Spellbook combo is set to 100. Every edge of a pair carries the pair’s strength. Direction is per edge: enabler to payoff when one side only enables and the other only pays off, otherwise none.

### 4. Engine or one-shot

`strength.engine_check()` follows `config/rules/engine.yaml`, in this order. Instants and sorceries are one-shot. A permanent with a `repeatable-` Oracle Tag, or one of a short list of engine tags such as `draw-engine`, is an engine. Otherwise each line of rules text is read with reminder text removed: a repeating trigger or an activated ability makes it an engine, a one-time “when” line or a keyword line is skipped, and any other line is a static ability, which counts. The result carries the reason and the matched tag or line, and Card insight shows it.

### 5. Card score

A card’s score is the sum of its five strongest partner strengths, divided by the best card’s sum, times 100. Lands score 0. If a stored result has edges without strengths, it falls back to counting linked cards.

### 6. Themes

A theme is a keyword marked `engine: true` that at least 3 deck cards hold (min\_cards in thresholds.yaml). Core cards hold only that engine keyword. Bridge cards hold several engine keywords. Gaps are partner keywords (from the relations) that fewer than 3 cards hold. Theme strength is its card count relative to the largest theme, 0 to 100. Cards holding no engine keyword are counted as outside any theme. The keyword map counts, per keyword, the holders and enabler or payoff split, and per relation, the number of linked card pairs.

**Example: your Tasha, the Witch Queen deck.** Four of its themes, from the stored analysis:

| Theme | Cards | Strength | Core | Bridge |
| --- | --- | --- | --- | --- |
| Instants and sorceries | 26 | 100 | 6 | 20 |
| Theft | 26 | 100 | 1 | 25 |
| Enchantments | 9 | 35 | 1 | 8 |
| Treasure | 3 | 12 | 0 | 3 |

Take Enchantments:

- **Strength 35:** it has 9 cards and the largest theme has 26.
- **Core card:** Propaganda holds no other engine keyword.
- **Bridge card:** Court of Locthwain is also in Theft and in the impulse draw theme.
- **Gap:** enchantment payoffs, have 0, need 3. The deck has enchantments but nothing that rewards them.

Treasure only just qualifies with 3 cards, and with 2 it would not be a theme. A support keyword (`engine: false`), such as ramp or card draw, never makes a theme however many cards hold it.

### 7. Health checks

| Check | Warns or fails when |
| --- | --- |
| Cards | Not exactly 100 (fail) |
| Lands | Fewer than 33 or more than 40 (warn) |
| Colour identity | A card is outside the commander’s identity (fail); no commander (warn) |
| Ramp, card draw | Fewer than 8 cards with the keyword (warn) |
| Removal | Fewer than 5 (warn) |
| Legality | A card is not Commander-legal (fail) |

The limits for lands, ramp, card draw and removal are in `config/rules/thresholds.yaml`.

### 8. Commander Bracket

Each rule can set a floor. The estimate is the highest floor, at least 2.

| Rule | Floor |
| --- | --- |
| Game Changers | 3 for one to three, 4 for four to six, 5 for seven or more |
| Fast mana Game Changers | 4 for one to three, 5 for four or more. The list is in thresholds.yaml. |
| Mass land denial | 5 |
| Extra turns | 4 when the count reaches the threshold in settings; fewer set no floor |
| Two-card combos | 4 (longer combos are listed and do not raise it) |
| Legality | none, shown as a fail |

Intent adjusts it: a target of Bracket 1 with no raising rule gives 1, a win by turn 4 gives at least 4, and “built for cEDH” gives 5. The rules can also reach 5 on their own. The brackets are named Exhibition, Battlecruiser, Clash, High-Power and Unlimited, following Wizards’ update of 14 December 2026. If the owner set a target, the result lists how far over it is and the cards to cut. Card badges (GC, COMBO, MLD, XT) come from the same signals.

### 9. Power score

Six sub-scores from 0 to 10, then a weighted average, then a clamp into the band for the bracket estimate.

| Sub-score | Weight | Calculation |
| --- | --- | --- |
| Speed | 1.0 | Curve score from average mana value (10 at 2.5 or lower, 0 at 4.5 or higher) plus 0.5 per ramp card |
| Consistency | 1.0 | 1.0 per tutor plus 0.6 per card draw |
| Interaction | 0.8 | 0.8 per removal plus 1.0 per wipe |
| Win power | 1.2 | 4 per two-card combo, 2 per longer combo, 1 per Game Changer, plus 10 times the share of non-land cards with a payoff role |
| Mana base | 0.6 | 10 for 34 to 38 lands (set in thresholds.yaml), minus 2 per land outside that range |
| Resilience | 0.6 | 1.2 per recursion card |

Bands: Bracket 1 is 1 to 3, 2 is 3 to 5, 3 is 5 to 7, 4 is 7 to 9, 5 is 7 to 10. The result keeps both the raw and the clamped score. Weights and per-card values are in `power-weights.yaml`. They are untuned.

## Rules and settings

| File or setting | Controls |
| --- | --- |
| `config/rules/keywords.yaml` | Keywords, patterns, Oracle Tag slugs, type words, relations and weights, `engine` flags, bracket signals |
| `config/rules/power-weights.yaml` | Power weights, per-card inputs, bracket bands |
| config/rules/thresholds.yaml | Health limits, mana base land range, theme minimum, Game Changer and fast mana limits |
| config/rules/engine.yaml | One-shot card types, engine Oracle Tags and the rules text patterns |
| `config/rules/llm.yaml` | Card pass batch size and prompt versions |
| Settings `extra_turn_threshold` | How many extra turn cards raise the floor to 4 |
| Intent answers | Target bracket, typical win turn, combo timing, cEDH |

## When a stored result counts as current

A stored result carries one analysis version: a hash of `keywords.yaml`, `power-weights.yaml`, `thresholds.yaml`, engine.yaml, themes.yaml, the card prompt version and two version constants in the code. It is current when that version matches, the extra turn threshold is unchanged, and the AI has not since answered for a card that was waiting on it. Otherwise the service answers “not analysed” and the hub re-runs the analysis, including for the deck list and the Focus graph. Rules files are read once per process, so restart the analysis service after editing one. A card data refresh only flags the deck as stale in the app.

## Known limits

- Tagging is regex over Oracle text, so it can miss wording it has no pattern for and match unrelated text. The AI card pass corrects some of this for decklist cards.
- One broad keyword can link many cards and dominate links and themes.
- Quantity is ignored for synergy and for most power inputs. Commander decks are singleton, so this rarely matters.
- Power and health look up `ramp`, `tutor`, `draw`, `removal`, `wipe` and `recursion` by id. The service refuses to start if one of them is missing from the rules file.
- A card that disappears from the card data makes the whole analysis fail with an unknown card error.
- The power score is a rough guide. There is no official scale.

## Where MVP3 touches the engine

| MVP3 feature | Engine stage |
| --- | --- |
| F4 relation check | Relations and weights in `keywords.yaml` |
| F5 power tuning | Power weights and sub-scores |
| F7 AI-made keywords | Tagging, relations, themes (AI keywords join through an overlay) |

## Deck themes

`deck_themes.py` shows what a deck is about as percentages, using `config/rules/themes.yaml`, which maps keywords to themes. Each nonland card in the deck and command zone scores 3 for a theme it pays off, 2 for one it enables, and 1 if only its card type puts it there. A card counts once per theme and can count for several. A card that both supplies and pays off a theme pays itself off, so it scores its higher role plus only a quarter of the other. A card never links to itself. Theft, Legends, Goad, Mill and Poison link a card that pays them off to cards that enable them, never two enablers. A theme’s percentage is its points divided by all theme points, so they add up to 100%. The Deck page shows them.

## Creature type synergy

`typal.py` makes keywords per deck from the Scryfall `typal-<type>` Oracle Tags. A card with the tag pays the type off. Creatures of that type, changelings and cards that make tokens of it are its members. A type counts when the deck has both. Links run only between a payoff and a member (weight 2), so two Wizards don’t link to each other, and each type also shows as a deck theme. Settings are the `typal` section of `config/rules/themes.yaml`.

## Planned changes to the engine (MVP3, decided)

These are decided, not built. This document describes today’s code until each one ships. One analysis version (F0.1) and the keyword id check (F0.4) are built and described above. So are the pair breakdown (F1) and engine clarity (F2). Card notes (F3) are built outside the engine: the AI gateway writes them from the stored result.

| Change | What the engine will do |
| --- | --- |
| Relation check (F4) | A script compares the 93 relations with Dropped on 2026-12-20: 97% of Spellbook combos are infinite loops, so they say little about normal synergy. No relations or weights changed. AI pair discovery runs per deck in F7. |
| Power tuning (F5) | A backend dry run shows each saved deck’s sub-scores and total before and after a weight change, with no UI. |
| AI-made keywords (F7) | The AI proposes new keywords. Code checks them (patterns compile, at least 2 cards match, no duplicate), and they are accepted automatically into a database overlay beside `keywords.yaml`. Each is flagged `ai_generated`, and the app shows an AI-generated label on it. Themes follow, since an engine keyword with 3 or more holders becomes a theme. |

## Improvements noted

Ideas raised while reviewing the engine. They are not built or scheduled.

| Improvement | Today | Needs first |
| --- | --- | --- |
| Let the user set the bracket bands and health check targets | Bands are in `power-weights.yaml` and health targets in `thresholds.yaml`, editable as files but not in the app. Power wants 34 to 38 lands and the health check 33 to 40. | Nothing (saved decks now refresh) |
| Always keep Oracle Tag tags, as the first-hand baseline | Built on 2026-12-19. The AI can no longer remove an Oracle Tag tag, and excluded card types no longer block one. | Nothing |
| The AI makes a new tag only when no Oracle Tag covers the idea | Only 148 of 4,611 Oracle Tags feed the 70 keywords. The planned AI keywords (F7) do not check the rest. | Change F7. Oracle Tags are mapped over time as cards need them, not all up front |
| Separate card types from strategies | “Instants and sorceries” and “Artifacts” count every card of that type, yet read as spellslinger and artifact decks. | The deck type list below |
| A curated list of deck types and styles. Built on 2026-12-20 as deck theme percentages | Themes are any engine keyword with 3 or more cards, so a deck can show many. [EDHREC’s tags](https://edhrec.com/tags) are a reference list. | Nothing |
| Creature type (subtype) synergy | Not covered. Wizard’s Staff (Equip Wizard) has the Oracle Tag typal-wizard, but no keyword reads it, so it is never linked to the deck’s Wizards. Link cards with a typal- tag (254 tags, 2,887 cards) to creatures of that type, and to cards that make them. | Built on 2026-12-20 (F8), see Creature type synergy above |
