> Exported from Claude artifact: https://claude.ai/artifact/Jm3YKEsyjnxmQ9jqYmwC7J
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# Analysis engine review

Dec 19, 2026 · @Donovan

Fix the bracket rules, stale results and dropped Oracle Tags first. Then narrow the links and themes, which the sensemaking goals depend on. No code has changed yet. All 173 tests pass.

## 1. Wrong today

| # | Change | Evidence | Size | MVP3 |
| --- | --- | --- | --- | --- |
| 1 | Update the bracket rules to the [14 December update](https://magic.wizards.com/en/news/announcements/commander-brackets-beta-update-december-14-2026) | Card data has the new 59 Game Changers, but the rules are old (detail below) | M | New |
| 2 | One analysis version, so stored results refresh | Power weights, AI tags and settings change without a refresh; Focus never checks | S | F0.1 |
| 3 | Never drop Oracle Tag tags | The AI removed them in 125 of 143 stored removals; excluded card types block them too | S | New |
| 4 | Stop if a keyword that scoring needs is missing | Renaming `ramp` or `draw` scores it as zero without an error | S | F0.4 |

## Bracket rules that changed

| Rule | The code does | The update says |
| --- | --- | --- |
| Names | Core, Upgraded, Optimized, cEDH | Battlecruiser, Clash, High-Power, Unlimited |
| Mass land denial | Lowest bracket is 4 | Not allowed below 5 |
| One extra turn card | Raises to 3 | Fine; the concern is taking more than one |
| Game Changers | 4 or more means 4 | 4 allows up to 6, so 7 or more means 5 |
| Fast mana Game Changers | Not checked | None at 3, up to 3 at 4 |

The two-card combo rule still matches. The power score bands follow the bracket, so they need a second look.

## 2. Needed for the sensemaking goals

| # | Change | Evidence | Size | MVP3 |
| --- | --- | --- | --- | --- |
| 5 | Make links more selective | In your Kilo deck, 924 of 1,953 possible card pairs are linked; a card links to 29 others on average | M | F4 |
| 6 | Themes become a curated list of deck types that need payoffs; card types stay as tags | Your last three decks show 13 to 15 themes each | L | New |
| 7 | Rank core pieces and measure how cohesive a deck is | Core and bridge only count keywords; nothing measures cohesion | M | New |

## 3. Clearer and cleaner

| # | Change | Evidence | Size | MVP3 |
| --- | --- | --- | --- | --- |
| 8 | Rename `is_engine` to `is_repeatable` and show its reason | “Engine” means three things in the code. A Signet counts as repeatable, Baleful Strix does not | M | F2 |
| 9 | Put thresholds in one rules file | Lands are 34 to 38 for power and 33 to 40 for health; only health ignores keywords on lands | S | New |
| 10 | Remove dead and duplicate code | The AI removed-tags list is never read, the card tags endpoint has no caller, unused parameters, repeated helpers, stale comments | S | New |
| 11 | Test real decks against the live rules | Most tests use an old 14-keyword rule set | S | F0.5 |
| 12 | Speed up combo matching | It takes about 0.5 s of every analysis | S | New |

## Suggested order

1. Items 2, 3, 4, 9 and 10: small, and they make later changes safe to check.
2. Item 1: the bracket update.
3. Items 5, 6 and 7, together with a list of deck types that you approve.
4. Items 8, 11 and 12, with the MVP3 work they belong to.
