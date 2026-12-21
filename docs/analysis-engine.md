> Exported from Claude artifact: https://claude.ai/artifact/95z4ghPeiJvWg98W9Rbjpm
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# How the analysis engine works

The analysis engine turns one deck version into a stored result: tags, synergy links and strengths, themes, health checks, Commander Bracket and power score. It uses rules only. The AI can add tags and remove tags that the rules guessed, but never a tag backed by an Oracle Tag. The AI can also propose new keywords (at most three per decklist). Code checks each one, accepted ones are applied to every deck without approval and labelled AI in the app, and all proposals are kept in llm.tag\_proposals. The engine itself calls no AI: it only reads the AI's stored answers and the accepted AI keywords. Written from the code in `services/deck-analysis-service/analysis/` on `main`, as of 2026-12-21 (after MVP3).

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
4. **Add the per-deck keywords.** Creature type keywords (`typal.apply`) and the accepted AI-made keywords (`ai_keywords.apply`) are added on top of the curated rules for this deck only. See the sections on each below.
5. **Find combos** (`service.matched_combos`). A Commander Spellbook combo counts when every card in it is in the deck.
6. **Build links** (`synergy.edges`). Two cards link when one holds keyword *a*, the other holds keyword *b*, and (*a*, *b*) is a relation in the rules.
7. **Score each link and pair** (`strength.annotate`). Gives every edge a strength 1 to 100, a direction and a combo flag.
8. **Count links and score cards** (`synergy.link_counts`, `synergy.scores`). Each card gets a 0 to 100 score.
9. **Estimate the bracket** (`bracket.estimate`), then **the power score** (`power.score`), which depends on the bracket.
10. **Derive the views**: stats, the keyword map, engine keyword themes, deck theme percentages and health checks.
11. **Store and return** the result in `analysis.deck_analysis`, replacing the old one for that deck version, with the analysis version it was made under.

Later reads return the stored result while it is still current (see below). The Focus graph is computed from the stored edges on demand, not from the database.

## What goes in

| Input | From | Used for |
| --- | --- | --- |
| Card data (text, type line, mana value, colour identity, Game Changer flag, legality) | `card.cards`, Scryfall | Tagging, cost, bracket, health |
| Scryfall Oracle Tags | `card.card_oracle_tags` | Tagging and bracket signals |
| Commander Spellbook combos | `card.combos` | Combo strength 100, bracket, power |
| AI card answers | `llm.card_llm_tags`, only when the text hash and prompt version match | Adding and removing tags |
| Keywords and relations | `config/rules/keywords.yaml` (70 keywords, 96 relations, 5 of them payoff only) | Tagging, links, themes, health |
| AI-made keywords | `llm.ai_keywords`, enabled rows only | Extra keywords and relations per deck |
| Theme mapping | `config/rules/themes.yaml` | Deck theme percentages, creature type synergy |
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

There are two theme views. The **deck theme percentages** on the Deck page come from the `themes.yaml` mapping; see Deck themes below. The **engine keyword themes**, described here, feed the Themes view of Synergy.

An engine keyword theme is a keyword marked `engine: true` that at least 3 deck cards hold (min\_cards in thresholds.yaml). Core cards hold only that engine keyword. Bridge cards hold several engine keywords. Gaps are partner keywords (from the relations) that fewer than 3 cards hold. Theme strength is its card count relative to the largest theme, 0 to 100. Cards holding no engine keyword are counted as outside any theme. The keyword map counts, per keyword, the holders and enabler or payoff split, and per relation, the number of linked card pairs.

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
| Lands | Outside the deck’s land range (warn); see Land range below |
| Colour identity | A card is outside the commander’s identity (fail); no commander (warn) |
| Ramp, card draw | Fewer than 8 cards with the keyword (warn) |
| Removal | Fewer than 5 (warn) |
| Legality | A card is not Commander-legal (fail) |

The limits for ramp, card draw and removal are in `config/rules/thresholds.yaml`.

**Land range.** One range, used by the health check and the power mana base, set from the deck’s curve (`deck.land_range`, the `lands` section of `thresholds.yaml`). Target = 30 + 2 × the average mana value of nonland cards, rounded half up, plus 1 when at least 25% of nonland cards cost 5 or more, kept between 32 and 40. The range is the target ± 2. An average of 3.0 gives 36 and a range of 34 to 38. Only the target is capped, so the range can run from 30 at the low end to 42 at the high end (target 40 gives 38 to 42).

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
| Mana base | 0.6 | 10 inside the deck’s land range (Land range above), minus 2 per land outside it |
| Resilience | 0.6 | 1.2 per recursion card |

Bands: Bracket 1 is 1 to 3, 2 is 3 to 5, 3 is 5 to 7, 4 is 7 to 9, 5 is 7 to 10. The result keeps both the raw and the clamped score. Weights and per-card values are in `power-weights.yaml`. They are untuned. `bash scripts/tune-power [weights.yaml] [out.csv]` scores every saved deck with the current weights and with a trial file, prints the totals before and after (clamped and unclamped) and writes a CSV. It stores nothing.

## Rules and settings

| File or setting | Controls |
| --- | --- |
| `config/rules/keywords.yaml` | Keywords, patterns, Oracle Tag slugs, type words, relations and weights, `engine` flags, bracket signals |
| `config/rules/power-weights.yaml` | Power weights, per-card inputs, bracket bands |
| config/rules/thresholds.yaml | Land range formula, health limits, theme minimum, Game Changer and fast mana limits |
| config/rules/engine.yaml | One-shot card types, engine Oracle Tags and the rules text patterns |
| `config/rules/themes.yaml` | Keyword-to-theme mapping, points (payoff 3, enabler 2, type 1), `self_payoff_share`, `commander_multiplier`, creature type settings |
| `llm.ai_keywords.enabled` | Switches one AI-made keyword off |
| `config/rules/llm.yaml` | Card pass batch size and prompt versions |
| Settings `extra_turn_threshold` | How many extra turn cards raise the floor to 4 |
| Intent answers | Target bracket, typical win turn, combo timing, cEDH |

## When a stored result counts as current

A stored result carries one analysis version: a hash of `keywords.yaml`, `power-weights.yaml`, `thresholds.yaml`, engine.yaml, themes.yaml, the card prompt version and two version constants in the code. It is current when that version matches, the extra turn threshold is unchanged, the AI has not since answered for a card that was waiting on it, no newer AI answer exists for a deck card (a re-check), and the set of enabled AI-made keywords is unchanged. Otherwise the service answers “not analysed” and the hub re-runs the analysis, including for the deck list and the Focus graph. Rules files are read once per process, so restart the analysis service after editing one. A card data refresh only flags the deck as stale in the app.

## Known limits

- Tagging is regex over Oracle text, so it can miss wording it has no pattern for and match unrelated text. The AI card pass corrects some of this for decklist cards.
- One broad keyword can link many cards and dominate links and themes.
- Quantity is ignored for synergy and for most power inputs. Commander decks are singleton, so this rarely matters.
- Power and health look up `ramp`, `tutor`, `draw`, `removal`, `wipe` and `recursion` by id. The service refuses to start if one of them is missing from the rules file.
- A card that disappears from the card data makes the whole analysis fail with an unknown card error.
- The power score is a rough guide. There is no official scale.
- 35 keywords have no payoff pattern or payoff Oracle Tag, so no card is tagged as paying them off.

## Deck themes

`deck_themes.py` shows what a deck is about as percentages, using `config/rules/themes.yaml`, which maps keywords to themes (34 themes; see [deck-types.md](deck-types.md)). Each nonland card in the deck and command zone scores 3 for a theme it pays off, 2 for one it enables, and 1 if only its card type puts it there. The commander’s points are doubled (`commander_multiplier` 2), since it is usually the card the deck is built around. A card counts once per theme and can count for several. A card that both supplies and pays off a theme pays itself off, so it scores its higher role plus only a quarter of the other (`self_payoff_share` 0.25). A card never links to itself. Theft, Legends, Goad, Mill and Poison link a card that pays them off to cards that enable them, never two enablers (payoff-only relations). Creature types and AI-made keywords each add their own theme. A theme’s percentage is its points divided by all theme points, so they add up to 100%. The Deck page shows them.

## Creature type synergy

`typal.py` makes keywords per deck from the Scryfall `typal-<type>` Oracle Tags. A card with the tag pays the type off. Creatures of that type, changelings and cards that make tokens of it are its members. A type counts when the deck has both. Links run only between a payoff and a member (weight 2), so two Wizards don’t link to each other, and each type also shows as a deck theme. A type shows as a deck theme only when at least half the deck’s creature cards are of that type, changelings included (`min_creature_share` 0.5). Below that its links stay, so Wizard’s Staff still links to the deck’s Wizards. Settings are the `typal` section of `config/rules/themes.yaml`.

## AI-made keywords

The AI gateway (`llm/keyword_proposals.py`) asks the AI for up to three keywords per decklist that the curated list misses. They build on Scryfall’s Oracle Tags: the prompt lists the tags that two or more deck cards hold and no curated keyword uses (at most 60), and a proposal names its enabler and payoff tags from that list, with regex patterns optional. Code accepts a proposal only when every check passes:

- The name is new and at most 40 characters.
- Each pattern is a valid regular expression of at most 200 characters, and together they match at most 1,500 Commander-legal cards.
- At most 3 relations, default weight 2.
- An Oracle Tag that no card holds is dropped. A tag a curated keyword already uses rejects the proposal as a duplicate of that keyword.
- A proposal whose deck cards overlap an existing keyword by 70% or more (Jaccard) is merged into that keyword, not added.

Every proposal and its outcome is stored in `llm.tag_proposals`; accepted ones go to `llm.ai_keywords` with no approval step. The engine (`ai_keywords.py`) reads the enabled rows on every analysis. A card gets the keyword when its Oracle ID is listed for a role, it holds one of the role’s Oracle Tags, its lower-cased Oracle text matches a pattern, or its AI card pass answer adds the keyword. A keyword counts in a deck only when one card pays it off and a different card enables it. The app labels these keywords AI, and setting `enabled` to false on a row switches one off.

**Re-check.** The AI card pass also checks cards against the enabled AI-made keywords. Card insight has “Re-check with AI” for one card, and the Deck page has “Re-check all cards with AI” (hub `POST /api/v1/decks/{deckId}/cards/{oracleId}/ai-recheck` and `POST /api/v1/decks/{deckId}/ai-recheck`). Both queue a forced card pass that re-asks the cards even when a stored answer exists.

## What MVP3 changed

MVP3 was built on 19-20 December 2026. See [mvp3-post-mortem.md](mvp3-post-mortem.md).

| Feature | Engine change |
| --- | --- |
| F0 foundations | One analysis version; required keyword ids checked at startup; limits in `thresholds.yaml`; Oracle Tag tags always kept |
| F1 score breakdown | Every edge keeps its factors (stage 3) |
| F2 engine reasons | `engine.yaml` rules with the reason shown in Card insight (stage 4). The optional AI engine flag was not built |
| F3 card notes | Outside the engine: the AI gateway writes a note per card from the stored result |
| Deck themes | `themes.yaml` mapping and percentages (Deck themes above) |
| F8 creature types | `typal.py` (Creature type synergy above) |
| F4 relation check | Built and removed on 2026-12-20: 97% of Spellbook combos are infinite loops, so they say little about normal synergy. No relations changed, but the one-shot factor went from 0.5 to 0.35 |
| Payoff gaps | Payoff sides added for Theft, Legends, Goad, Mill and Poison |
| F7 AI-made keywords | Per-deck overlay from `llm.ai_keywords` (AI-made keywords above) |
| F5 power tuning | `scripts/tune-power` dry run (stage 9); the weights stay at their defaults for now |
| Close-out (2026-12-21) | Commander counts double in themes; creature type themes need half the creatures; one curve-based land range; AI keywords built on Oracle Tags; AI re-check per card and per deck |

## Improvements noted

Ideas raised while reviewing the engine. They are not built or scheduled.

| Improvement | Today | Needs first |
| --- | --- | --- |
| Let the user set the bracket bands and health check targets | Bands are in `power-weights.yaml` and health targets in `thresholds.yaml`, editable as files but not in the app. Power wants 34 to 38 lands and the health check 33 to 40. | Nothing (saved decks now refresh) |
| Payoff detection for the remaining keywords | 35 keywords have no payoff pattern or payoff Oracle Tag. 22 are covered by a related keyword’s payoff and 11 are support keywords; only recursion and spell copy are real gaps. | A payoff side for recursion and spell copy |
| Separate card types from strategies in the engine keyword themes | “Instants and sorceries” and “Artifacts” count every card of that type there. The deck theme percentages already score a type-only card at 1. | Nothing |
