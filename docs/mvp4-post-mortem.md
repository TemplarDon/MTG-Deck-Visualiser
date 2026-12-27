# MVP4 post-mortem

Dec 27, 2026

## Summary

MVP4 adds help with building a deck: card suggestions, a cut list, a before and after comparison, AI explanations, and a chat on every deck. It went from plan to live in about 27 hours, Dec 26 13:35 to Dec 27 16:20, in 7 commits. Five of the six steps were built and one was dropped.

- **Planned in** [mvp4-plan.md](mvp4-plan.md) and [mvp4-chat-plan.md](mvp4-chat-plan.md). The first outline is in [mvp3-mvp4-plan.md](mvp3-mvp4-plan.md).
- **Built:** Engine suggestions and cuts, what-if, the Suggestions page, AI explanations, the chat. Also a safer live setup, which was not planned.
- **Dropped:** the EDHREC list. It needs permission we are unlikely to get.
- **Biggest lesson:** the tests and a fake AI showed that the chat worked, but not whether its advice was good. A paid check of $2.50 found three problems that they could not.

## Timeline

Newest first.

| When | Commit | What landed |
| --- | --- | --- |
| Dec 27 16:20 | - | Deployed. Migration 00018 ran and the chat was switched on |
| Dec 27 16:18 | 1dcbda8 | Live runs only from built images |
| Dec 27 15:38 | 29fc32b | Step 6: the chat |
| Dec 26 22:39 | bdf5e52 | Step 5: AI explanations on request. Step 4 (EDHREC) dropped |
| Dec 26 22:14 | 7528b5e | Fairer cut list, plainer gap headings |
| Dec 26 15:32 | 3059ebf | Step 3: Suggestions page with trial list |
| Dec 26 15:08 | 165b9a2 | Steps 1 and 2: Engine suggestions, cut list, before and after |
| Dec 26 13:35 | a0a80c0 | The plan |

## Planned and built

| Planned | Outcome |
| --- | --- |
| A cut for each suggested card | **Changed.** Cards to add and cards to cut are separate lists (Donovan's decision) |
| AI ranks the suggestions | **Changed.** The engine picks and ranks. AI only explains a card, when asked |
| Chat with read-only tools and a what-if | **Built.** Eight tools, and the AI reaches only the deck it is opened on |
| You apply a swap as a new deck version | **Changed.** The app never edits a saved deck. You copy the changes and make them yourself |
| Card search | **Built,** as one of the chat's tools |
| A second lane for AI jobs | **Built differently.** The chat has its own worker, apart from the job queue |
| Streaming replies | **Not built.** The page shows progress, then the whole answer. You can leave and come back |
| Monthly limit on AI use | **Built for the chat:** 30 messages a day and 300 a month, shared. Explanations have a daily limit of 50 |

## Results

| Measure | Result |
| --- | --- |
| Suggestion ranking, hidden-card test | Beats popularity alone on 5 of 6 decks |
| Chat, paid check | 36 of 36 questions answered, 8 seconds on average, 19 at most |
| Cards the chat recommended | None unknown, illegal, off-colour or unchecked in the 36 answers |
| Cost of a chat message | About 3.4 cents on average in the paid check. The first live one cost up to 4.9 cents |
| AI spending to build the chat | About $4.20: trial $1.63, paid check $2.50, first live question $0.05 |
| Deploy | The app was back in 12 seconds. The saved deck's analysis and suggestions were identical |

**Tests at the close:** 586 Python and 109 browser tests pass, and so do all Go tests. The suites were run one by one, not with `scripts/test-all.sh`. The browser tests ran before the last commits, which did not touch the web app.

## What went well

- **Checking the idea before building it.** The suggestion method was tried on six decks first. That showed false gaps from mana rocks, so the rule was changed before any code. The chat was tried with 12 real questions before its tools were built.
- **Decisions came first.** One agent, a tab per deck, that deck only, theme before staples: all were settled before the build.
- **Code checks what the AI says.** Every card in an answer is looked up for legality, colours and whether the AI read its text.
- **Tried on a copy.** The chat, its migration, a restart and a failed service were all tried on a copy of the database, so the deploy held no surprises.
- **Spending was capped by code.** The paid check ran behind a gatekeeper that would have stopped it at $3.
- **A way back.** A full backup was made and most of the old images were kept before the deploy.

## What went badly

- **Faults in the advice were found late.** The chat was finished before anyone read its real answers. Reading them showed that:
  - it recommended Krark-Clan Ironworks four times without saying that it completes 8 or 9 combos in that deck
  - after a deck change, it did not know which figures had stayed the same
  - with 6 AI calls a question, 3 of 9 answers to the hardest questions recommended cards it had not tested. The limit is now 8
- **Cost estimates were too low each time.** 2.4 cents a message after the trial, 3.4 in the paid check, up to 4.9 for the first live question. The trial had fewer tools and only short conversations.
- **Live followed the project folder.** The Python services read their code from the folder being worked in, so any restart could have put unfinished work live. This came to light only when Donovan asked how dev and live were split.
- **The test script touched the live database.** `scripts/test-db.sh` applied new migrations to it. This was found and fixed while building the chat.
- **The chat was one very large commit.** Six sub-steps, 95 files and about 12,700 added lines sat uncommitted until the end. That is hard to review or undo in parts.
- **Nothing was backed up off the PC.** Nine commits, back to the end of MVP3, existed only there until Dec 27.
- **A layout flaw reached live.** In a window about 1,000 pixels wide, the conversation title shrinks to one letter.
- **Status lines in the docs went stale.** Several files still said MVP4 was not built after it was live.

## Lessons from MVP3: were they followed?

| Lesson | Followed? |
| --- | --- |
| Check the idea with a quick count first | Yes, for suggestions and chat |
| Ask for the scoring rule, not just the feature | Partly. The cut list's scoring changed after the page was built |
| Write down every change from the plan | Yes, in the plans and commit messages |
| Add a keyword health test | Yes, in `test_live_rules.py` |
| Close each phase against its plan | Partly. Done here, at the end, not after each step |
| Check on saved decks between commits | Yes, with `scripts/check-suggestions`. The decks only check the logic; nothing is fitted to them |

## Loose ends

**From MVP4**

- [ ] Fix the squashed conversation title in narrow windows.
- [ ] Check the real cost on OpenAI's usage page after a week of use. If most messages cost 5 cents, 300 would be about $15 a month.
- [ ] Decide whether the GitHub repository should be public. It is now. A search of the MVP4 commits found no secrets or email address.
- [ ] Resumable, word by word answers: planned in [mvp4-chat-plan.md](mvp4-chat-plan.md), not built.
- [ ] A chat about an idea with no deck yet: not planned. A list has to be saved as a deck first.
- [ ] A payoff tag does not say what it needs, so a few suggestions miss the point ("Whenever a Dragon enters" counts for any creature).
- [ ] Remove the `before-chat` images once the chat has run well for a while.

**Still open from MVP3**

- [ ] Set a real Postgres password. The default `dev_postgres` is still in use. The database is only reachable from this PC.
- [ ] Decide when old backups are deleted. Today never: 108 files, 70 MB.
- [ ] Tune the power weights with `scripts/tune-power`.
- [ ] In-app settings for bands, targets and weights.

## Lessons for MVP5

MVP5 is accounts, so mistakes there can expose people's data.

1. **Try the real thing early.** Read real AI answers, or walk through a real sign-up, halfway through the build and not at the end.
2. **Commit each sub-step** once its tests pass, and push at the end of each day.
3. **Know what a deploy changes.** Use the copy of the app from step 6.6 as a standing dev setup with its own database, so accounts are never first tried on live.
4. **Give costs as a range,** and measure them again when the feature is complete.
5. **Settle who sees what before building.** Everyone can read every conversation today, and the message limits are shared. Accounts have to change both, and existing decks and chats need an owner.
6. **Close the password loose end first.** It has been open since MVP3 and matters more once accounts are stored.
7. **Update status lines in the same commit** as the work they describe.
