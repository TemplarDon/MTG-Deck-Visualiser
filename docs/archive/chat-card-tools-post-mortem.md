# Chat card tools: post-mortem

Jan 2, 2027

## Summary

The chat now finds cards through tools that run fixed steps in code, and every card from outside the deck carries a record of the search that found it. Two plans, built and deployed in one day, in 22 commits, Jan 2 00:59 to 18:37.

- **Planned in** [chat-card-search-plan.md](chat-card-search-plan.md) (cards only from searches, with evidence) and [chat-workflow-tools-plan.md](chat-workflow-tools-plan.md) (`find_cards`, `find_similar`, job counts, a smaller prompt).
- **Built:** the evidence rule, oracle tag search, "cards like X" search, `find_cards`, `find_similar`, job counts in `get_suggestions`, a prompt of 5,686 characters (from 9,718), smaller tool definitions and deck brief, page words, and trial figures for cost and repeats.
- **Skipped:** the before and after line written by code (workflow step 5). It only helped when the AI skipped `try_changes`.
- **Fixed on the way:** a combos query that ran on every search, suggestion and what-if took 0.35 s; it now takes 0.02 to 0.13 s. And a Synergy page bug that lost a pick on a quick second click.
- **Result:** the paid trial passes on deck 58 (48 answers, 3 repeats), at $0.024 an answer against $0.032 to $0.036 on Jan 1, with no card that no search found.
- **Closed as developed enough** on Jan 2, 2027. What is left is listed under [Remaining items](#remaining-items).

## Timeline

Newest first. Times are local.

| When | Commit | What landed |
| --- | --- | --- |
| Jan 2, after 18:37 | - | Deployed with `docker compose up -d --build`. Trial passed |
| Jan 2 18:37 | 26e4691 | Faster combos query. Six `find_similar` calls at once had queued past the 10-second tool limit in the trial |
| Jan 2 18:28 | 3f2a7db | Trial figures: tokens, AI calls, how alike repeats are |
| Jan 2 17:24 | 8d74f76 | Synergy pick fix (found by the full test run, not part of the plan) |
| Jan 2 16:57 | 701d8bd | Page words for the new tools |
| Jan 2 16:24 | 04bde2e | Smaller prompt, tool definitions and deck brief |
| Jan 2 16:09 | 498f314 | Prompt points to the new tools; full-deck add fix |
| Jan 2 15:53 | 44a07b9 | Step 5 skipped |
| Jan 2 15:43 | b3d1214 | Job counts in `get_suggestions` |
| Jan 2 15:38 | 7c764a0 | `find_similar` |
| Jan 2 14:46 | 6aef95b | `find_cards` |
| Jan 2 12:21 | b93f24e | "Cards like X" search, trivia tag list and its review script |
| Jan 2 01:28 to 11:07 | 5223b86 to 3d1c0f5 | The workflow tools plan and its decisions |
| Jan 2 00:59 to 01:19 | 96b4450 to 9693fa5 | Cards only from searches: tag search, `find_tags`, evidence per card, the trial on the gateway's own agent |

## What the trial shows

Deck 58, gpt-6.2-sol. The Jan 1 runs asked each question once; the Jan 2 runs asked each three times.

| | Jan 1 (two runs) | Jan 2, first run | Jan 2, after the combos fix |
| --- | --- | --- | --- |
| Passed | No | No: `find_similar` timed out | **Yes** |
| Cost per answer | $0.032 to $0.036 | $0.025 | **$0.024** |
| Tool calls per answer | 2.9 to 3.2 | 2.7 | 2.6 |
| AI calls per answer | not measured | 3.5 | 3.4 |
| Input / cached / output tokens per answer | not measured | 18,426 / 8,310 / 358 | 18,620 / 8,838 / 365 |
| Cards from a tag search | | 29 of 52 | 40 of 55 |
| Cards no search found | | 0 | 0 |
| Alike (cards to add every repeat names) | not measured | 0.57 | 0.57 |

What each AI call sends before any tool result, measured on deck 58:

| Part | Before | After |
| --- | --- | --- |
| Prompt | 9,718 | 5,686 |
| Tool definitions | 10,497 (11 tools) | 6,868 |
| Deck brief | 4,096 | 2,388 |
| First call in all | 23,000 | 15,977 |

Questions that explain or judge give the same cards every time (1.00). Questions that find cards mostly don't: staples, Bracket 3, one weakness, power, blue card draw and Tasha were 0.0 to 0.2. "What else does what Memory Plunder does?" went from 0.5 to 1.00 once `find_similar` stopped timing out.

## What went well

- **Code over prose.** Each workflow that moved from the prompt into a tool is now followed every time: `find_tags` was never called in the Jan 2 runs, and the staples question called `get_suggestions` in every repeat.
- **Measuring result sizes on live data before choosing limits.** The first `find_similar` dropped 9 to 11 cards at the 8,000-character limit; 20 cards with 8 texts fit for every case tried.
- **The schema was the cheap win.** Titles and "or null" options were a third of the tool definitions. Leaving them out of what the AI is sent, while the gate still checks the full model, saved more than shortening the descriptions.
- **A review at each step** caught a trivia tag (`meme`), a plan count that would have disagreed with the deck page, and the "tags a or b" wording.

## What went badly

- **The first trial failed for a reason the tests could not see.** The trial runs the analysis in-process with one connection per deck, so six questions queued behind a slow combos query. No unit test runs tools at once.
- **Evidence has a way round it.** The AI names a card it remembers, then searches for that name ("force of will", "swiftfoot boots"), and the search counts as evidence. This is the likely reason the card-finding questions vary so much between repeats.
- **No "before" figures.** Tokens, AI calls and repeats were only measured from Jan 2, so the gain in consistency can't be shown; the cost drop can.

## Remaining items

Not built, or still open, when the feature was closed. The gaps that affect the live app are also in [developer-guide.md section 9](../developer-guide.md#9-known-gaps-and-gotchas).

| Item | Where it stands |
| --- | --- |
| A remembered card searched by name counts as evidence | Open. Options: don't count a `search_cards` or `find_cards` word search that matches one card's name, or send it back like `not_found`. Needs a decision |
| Card-finding answers differ between repeats | Alike 0.0 to 0.2 on six questions. Likely tied to the item above; measure again after it |
| Before and after line written by code | Skipped (workflow step 5). Look again if the trial keeps missing the line; it didn't fail on it on Jan 2 |
| A cheaper model (gpt-6.1-terra) on the same trial | Not run. Part of the model comparison, set aside on Jan 2 |
| "Cards like" a card with only common tags | Left as it is. Island returns popular cards sharing `activated-ability`; `shares_tags` shows how loose the match is |
| Words the tag lookup can't match | "save mana" never finds `cost-reducer`. Embeddings only if the trial keeps missing tags |
| The trial queues tool calls | One database connection per deck, and the 10-second tool limit counts the wait. Fine since the combos fix; a connection per question would match live |
| What the smaller prompt and brief dropped | Full type lines (left to `get_deck_cards`) and a few answer details (what a combo makes, what a figure doesn't tell you, what is lost without a card). The trial passed, but nothing checks them one by one |
| The live chat after the deploy | Pages and endpoints checked (200); no paid question was asked on live |

## Lessons

- Move a rule into code when the trial shows the AI skipping it; keep in the prompt only what needs judgement.
- Run the paid trial with questions at once, as users would, before trusting timings from single calls.
- Measure what you want to improve before changing it, or the gain can't be shown.
- Evidence that the AI can produce itself (a search for a name it chose) is not evidence; check what a source proves, not only that it exists.
