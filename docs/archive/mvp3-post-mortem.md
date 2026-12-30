> Exported from Claude artifact: https://claude.ai/artifact/68rUfRS26eSE3ZHVhAPPqt
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# MVP3 post mortem

Dec 21, 2026 · @Donovan

## Summary

MVP3 shipped in about 15 hours of commits, 19 Dec 20:51 to 20 Dec 11:42, as 11 commits. Seven of the eight planned features landed; F4 (keyword relation check) was built and then removed. The build was fast because the plan was settled first and each phase was committed whole, but several pieces changed shape after you saw them.

- Planned in [MVP3 breakdown: features and tasks](https://claude.ai/artifact/RfwWxZtifzceSia2xJ72Gi), written and agreed on 19 Dec.
- Built: F0 foundations, F1 score breakdown, F2 engine reasons, F3 deck notes, deck theme percentages (added mid-build), F8 creature type synergy, F6 paste and file import, F7 AI-made keywords, F5 power tuning command.
- Dropped: F4, because 97% of Spellbook combos are infinite loops and say little about normal synergy.
- The UI work of 18-19 Dec (v5 layout, Cards view, stacks, animations, render fixes) came before MVP3 and is not reviewed here.

## Timeline

Newest first. Two commits rename or remove work committed under 15 minutes earlier (273c2e3, 3fdfae0).

| When | Commit | What landed |
| --- | --- | --- |
| 20 Dec 11:42 | 9ed0cbf | F5: `scripts/tune-power` scores every saved deck with current and trial weights, stores nothing |
| 20 Dec 11:05 | 329c07f | F7: AI proposes up to 3 keywords per deck, code checks them, accepted ones apply to all decks, labelled AI |
| 20 Dec 10:49 | 4cae10c | F6: paste and .txt/.csv import; no double saves, reimport keeps choices, commander swap fixed, size limit |
| 20 Dec 00:56 | e4daf63 | Payoff and enabler sides filled for Legends, Goad, Mill and Poison |
| 20 Dec 00:47 | 487f6a6 | Theft gets a payoff side; self-payoff counts 0.25 |
| 20 Dec 00:38 | 3fdfae0 | F4 removed; one-shot factor 0.5 to 0.35 |
| 20 Dec 00:29 | 273c2e3 | “Lift” renamed to “times chance” |
| 20 Dec 00:24 | 265ff7c | Phase C: F8 creature type synergy and the F4 relation check |
| 20 Dec 00:01 | 3aa4e8c | Deck themes as percentages (payoff 3, enabler 2, type only 1) |
| 19 Dec 21:31 | 4721555 | F1 score breakdown, F2 engine reasons from `engine.yaml`, F3 per-card deck notes |
| 19 Dec 20:51 | 349b0de | F0: one analysis version, AI retries, Host/Origin checks, backups, `test-all.sh`, 14 Dec bracket update |

## What went well

- **Plan before code.** The breakdown named phases, sizes, services and your decisions before any build. Each phase then landed as one commit with a clear message.
- **Foundations first paid off.** The analysis version (F0.1) let later changes to weights, keywords and AI output refresh saved decks without manual steps. F5 and F7 both lean on it.
- **Tests rode along.** Every feature commit added tests: `test_engine.py`, `test_deck_notes.py`, `test_ai_keywords.py`, `test_keyword_proposals.py`, `test_tune.py`, plus Playwright specs for insight and AI keywords. One command, `bash scripts/test-all.sh`, runs them.
- **Small tasks for cheap models.** F6 and F7 were split into small subagent tasks, as you asked, and still came in at about 2,100 and 1,300 added lines with tests.
- **Your review caught real problems fast.** The F4 combo check, the theme thresholds and the word “lift” were all corrected within an hour of being shown.
- **Data over guesses.** Engine rules moved to `config/rules/engine.yaml` and themes to `themes.yaml`, so you can tune them without code changes.

## What went badly

- **F4 was built before its premise was checked.** The relation check shipped at 00:24 and was removed at 00:38. A five-minute count of how many Spellbook combos are infinite loops would have shown it could not judge normal synergy.
- **Themes needed a second design.** The first draft used card-count thresholds; you wanted a keyword-to-theme mapping with points summed into a percentage. The rule was not asked about before drafting.
- **Gaps found only by looking.** Theft had no payoff side, and Legends, Goad, Mill and Poison had missing sides. 35 keywords still have no payoff pattern or payoff Oracle Tag. Nothing in the tests flags a keyword with only one side.
- **Quiet deviations from the plan.**
  - F3: the plan had a separate generic note per card, cached globally. The build reuses the card pass note as the general note.
  - F7: the plan said the card pass re-checks cards for new AI keywords. It does not; only the proposal’s regex patterns match cards.
  - F2: the optional AI engine/one-shot flag in the card pass was not built; engine calls come from rules only.
  - F8: the plan said a creature type becomes a theme when enough cards share it, with the number set against your decks. No such number was set.
- **F0.2 is half done.** Host and Origin checks and JSON-only writes landed, but Postgres still falls back to `dev_postgres` in `docker-compose.yml` and `.env.example`.
- **Late-night batch.** Seven of the 11 commits landed between 20:51 and 00:56, several minutes apart, which left little time to test each against real decks before the next.

## Open decisions and loose ends

- [x] Does Tap and untap score too high in deck themes? Left as it is (2026-12-21).
- [x] Should the commander weigh more in theme percentages? Yes: it counts double.
- [x] Payoff detection: recursion and spell copy, the only real gaps, were filled on 2026-12-23, and a keyword health test now guards it. Full list in [keyword-list.md](../keyword-list.md#payoff-coverage-checked-2026-12-21).
- [x] AI keyword re-check: built, per card on Card insight and per deck.
- [x] How many cards make a creature type a theme (F8)? Half the deck’s creatures.
- [ ] Set real Postgres passwords (F0.2) and decide when old backups get deleted (today never).
- [ ] Power weights: defaults kept for now; tune later with `scripts/tune-power`.
- [x] Lands mismatch fixed: one land range from the deck’s curve.
- [ ] In-app settings (power bands, health and land targets, power weights): left for later (2026-12-21). Until then they are edited in `config/rules/*.yaml`.
- [x] The db container restarts with Docker (2026-12-23).
- [x] [analysis-engine.md](../analysis-engine.md) brought up to date with MVP3 on 2026-12-21 (deck themes, creature types, AI-made keywords, power tuning).
- [ ] Code review leftovers not placed: one analysis call per deck on the deck list, request id and logging in Python.

## Lessons for MVP4

1. **Check the premise of an analysis feature with a quick count before building it.** F4 would have been dropped at planning time.
2. **Ask for the scoring rule, not just the feature.** Themes and self-payoff both changed once you saw the numbers. A one-line “how should this be scored?” question up front saves a draft.
3. **Write down every deviation in the commit message and the breakdown doc.** The F3 and F7 changes are only recorded in working notes today.
4. **Add a keyword health test.** Fail when a keyword has a payoff side but no enabler side, or the reverse, so gaps show up in `test-all.sh` instead of in your review.
5. **Close a phase against its plan.** Before calling a phase done, tick each planned bullet as built, changed or dropped. F0.2 passwords and the F8 theme threshold slipped through this way.
6. **Test on your saved decks between commits.** Run the analysis on real decks after each tuning change, not only the unit tests, before stacking the next change on top.
