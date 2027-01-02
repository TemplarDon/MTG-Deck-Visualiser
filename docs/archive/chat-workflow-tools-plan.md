# Chat: workflow tools

Jan 2, 2027. Built and deployed Jan 2, 2027, except step 5 (skipped); closed the same day. Results and what is left: [chat-card-tools-post-mortem.md](chat-card-tools-post-mortem.md). Goals: reliable answers, lower cost, and room for weaker models. Builds on [chat-card-search-plan.md](chat-card-search-plan.md) and [chat-design.md](../chat-design.md).

## Goal

The steps a good answer always needs run in code, not on the AI's memory of the prompt. The AI still reads the question, picks tools and writes the answer. A few new tools each run a fixed sequence inside one call, and code adds the before and after figures itself.

What this is for:

1. **Reliable answers.** The same deck and question get the same cards more often.
2. **Lower cost.** The prompt gets smaller, because rules that code carries out leave it, and there are fewer AI calls per message. Every AI call sends the prompt, the tool descriptions, the deck and every earlier tool result again, so both savings repeat on each call.
3. **Weaker models can still do the job.** A short prompt with fewer rules, and fixed steps inside tools, asks less of the model. This is what makes a cheaper model worth trying later.

## Why

Several prompt rules are workflows written in prose. The AI follows them most of the time, not every time:

| Rule in `agent/prompt.md` | What the trials showed (Jan 2, 2027, deck 58, gpt-6.2-sol) |
| --- | --- |
| "look up tags with find_tags, then always search with the one or two that fit best" | Run 1: the Tasha question looked up tags and never searched. Fixed in run 2 only by rewording |
| "search once for each of ramp, card_advantage, removal, board_wipes and protection, with the most played first" | Followed in both runs: 5 searches, or half the tool budget of 10 |
| "run try_changes with exactly the cards you will recommend", then a "Before and after:" line | Run 2: the staples answer ran it and left out the line |
| "Which other cards do what X does?" | No tool does this. The AI guesses words or tags. Run 1 fell back to a word search |

Weaker models will miss these rules more often. Comparing models is a later task (see [Out of scope](#out-of-scope)).

## What is not changing

- The agent loop, the nine tools, the gate, the answer format and the evidence rule (`not_found`). The new tools record evidence like `search_cards` does.
- No router that sorts the question into a fixed pipeline first. Many questions mix kinds ("Get this to Bracket 3 without losing the theme"), and a wrong guess would send the whole answer down the wrong path. Look again only if the model comparison shows weaker models can't pick tools.

## Changes

### 1. `like_oracle_id` in `/search` (deck analysis service)

Cards that share the most rare oracle tags with a named card. Each shared tag counts `ln(tagged cards / cards with that tag)`, where tagged cards is every card with at least one oracle tag (36,605 on Jan 2, 2027). A tag on few cards says more about what a card does, so it counts more: `theft-cast` (216 cards) counts 5.1, `single-target-instant-sorcery` (4,726 cards) counts 2.0. The filters of the search (colours, legality, type, mana value) then choose which of the ranked cards are shown.

Checked against the live data:

| Card | Best matches |
| --- | --- |
| Memory Plunder (unweighted count) | Arcane Heist, Wrexial, Sorcerous Squall, Diluvian Primordial, Jace's Mindseeker |
| Tasha, the Witch Queen (weighted) | Nita, Forum Conciliator, Soundwave, Diluvian Primordial, Ineffable Blessing, Jeleva, Chaos Wand |

| File | Change |
| --- | --- |
| `contracts/common.yaml` `CardSearchRequest` | `like_oracle_id: string`. With it, results rank by shared tag weight, then the usual order. Other filters still apply |
| `contracts/common.yaml` `FoundCard` | `shared_tags: [string]`, set with `like_oracle_id`, best first, up to 5 |
| `analysis/search.py` | The ranking. Tag weights come from `oracle_tags.tags()` (already cached by card data version). A card with no tags, or none shared, is left out |
| `analysis/tests/test_search.py` | Ranking, the filters still apply, a card with no tags finds nothing |

Then `scripts/gen.sh`.

### 2. `find_cards` (chat tool, `agent/tools/cards.py`)

For "cards that do X". Code looks through every tag that fits and every card those tags hold. The AI judges which tags fit and which cards to recommend: code never cuts the list to its own best guess.

**Why the AI chooses the tags** (measured Jan 2, 2027, by `oracle_tags.find` on the live data):

| Words | Tags the lookup matches | Cards in the top 25 of them | The right tag |
| --- | --- | --- | --- |
| "copy abilities" | 170 | 16,739 | `copy-ability`, 1st |
| "lands that ramp" | 134 | 2,822 | `land-ramp`, 1st |
| "cast cards from opponents" | 161 | 4,011 | `theft-cast`, 3rd |
| "cast spells you don't own" | over 1,000 | 2,493 | `theft-cast`, 33rd |
| "cheaper spells" | 85 | 4,813 | `cost-reducer`, 42nd |
| "save mana" | 112 | 4,107 | `cost-reducer` not matched |

A tag matches if any word is in its name or description, so the lookup finds the right tag but not always near the top. Searching every match gives thousands of cards, and searching only the top few misses the right tag. Only words in every tag name is too strict: "save mana" and "protect my commander" then match nothing. So code gives the AI the whole list of tags, and the AI picks from it.

| Input | |
| --- | --- |
| `about` | A few words on what the cards do, e.g. "cast cards from opponents" |
| `tags` | Tags the AI chose from an earlier result, up to 10 |
| `job`, `card_type`, `min_mana_value`, `max_mana_value` | As in `search_cards` |

One of `about` or `tags` is needed. The search always keeps to the deck's colours and Commander legality, and leaves out cards already in the deck.

**With `about`:**
1. Every tag the lookup matches, up to 40, each with its description cut to 60 characters (left out when it has none) and card count.
2. The 10 cards that hold the most of those tags, each weighted by how rare it is, with the tags each card holds.
3. A search by the words in `about`, best 10 by the usual order. Small words (from, the, your…) and plural s are dropped first, because a card must have every word.

The AI then picks the tags that fit and calls `find_cards` again with `tags`, or recommends from the cards already shown.

**With `tags`:** every card that holds at least one chosen tag, ranked by the chosen tags it holds (each weighted by how rare it is), then most played.
- The best 25 are shown by name with their tags, and the best 10 also with their text, so the result stays under the 8,000-character limit.
- The result says how many cards there are in all. When there are more than 25, the AI can narrow by `job`, `card_type` or mana value, or read any card's text with `get_cards`.

Each card says what found it (`"found_by": "tags theft-cast, cast-from-graveyard"` or `"words"`).

Evidence: each card shown, with or without its text, is recorded with the search that found it, e.g. `{"oracle_tags": ["theft-cast"]}`. The page then says "Found by a search: tag theft-cast".

What this fixes: the first call already brings back cards. If the AI stops after one call, as it did with `find_tags` on the Tasha question, it still has searched cards to recommend.

Cost: usually two calls, one with `about` and one with `tags`, where today it is two to four. The searches inside use the same prepared deck, which `search.py` keeps for 120 seconds, so they are quick.

`find_tags` and `search_cards` stay, for searches that don't fit.

### 3. `find_similar` (chat tool, `agent/tools/cards.py`)

For "cards like X" and "which other cards do what X does?". Decided Jan 2, 2027: its own tool, not an input of `find_cards`, so each tool does one thing and its description stays short.

| Input | |
| --- | --- |
| `card` | A card name, in the deck or not |
| `job`, `card_type`, `min_mana_value`, `max_mana_value` | As in `search_cards` |

Inside: the card's name is resolved as `get_cards` does, then one `like_oracle_id` search (step 1), in the deck's colours, legal in Commander and leaving out cards already in the deck.
- The best 20 are shown by name with up to 3 tags each shares with the card, rarest first, and the best 8 also with their text. Its cards tend to have long texts, so it shows fewer than `find_cards`; measured on live data, this stays under the 8,000-character limit.
- The result also gives up to 10 of the card's own tags, so the AI can call `find_cards` with some of them, and how many cards share a tag in all.
- A card with no tags gets an error that says so and suggests `find_cards` with words.

The result says once which card the others are like. Evidence is recorded as `{"like_card": "Memory Plunder"}`, and the page says "Found by a search: cards like Memory Plunder" (`components/chat/words.ts` `filtersText` learns `like_card`).

What this fixes: in run 1 the Memory Plunder question fell back to a word search. This is one call, and the same card gets the same list every time.

### 4. Job counts in `get_suggestions` (chat tool, `agent/tools/deck.py`)

For "which staples am I missing?". Decided Jan 2, 2027: no new tool. `get_suggestions` already has a category for each job (ramp, card_advantage, removal, board_wipes, counterspells, protection, tutors), 10 cards each. They are ranked by support for the deck's themes times popularity, and plain staples fill the room left, most played first. The AI lacks only how far the deck is from each job's minimum.

Each category that is a job gains `in_deck` (how many of the deck's commander and main cards that are not lands do it, counted as the deck health checks count, so the chat and the Deck page give the same number; card advantage counts `draw` only, like its health check) and `minimum` where there is one. The minimums are the health ones in `thresholds.yaml` (ramp 8, draw 8, removal 5) and `job_minimums` in `suggestions.yaml` (wipes 2), as `analysis/suggest.py` `job_minimums` reads them. Both show in the summary call, the one with no gap or category, beside the top 3 cards of each category.

- One call answers the staples question, and the same deck gets the same answer every time.
- The chat suggests the same cards as the deck page's Suggestions tab.
- Counted in the gateway from the analysis it already has, so no contract change.
- If a most-played-only list is wanted later, a `most_played` input on `get_suggestions` would give it.

### 5. Before and after by code: skipped

Decided Jan 2, 2027: not built. It only acts when the AI skips `try_changes` for its exact cards, a branch off the happy path, and it would add a what-if call and rewrite the answer's text after the AI has written it. The prompt keeps asking for `try_changes` with the exact cards and for the "Before and after:" line, and the trial checks both. Look again if the trial keeps missing the line.

### 6. Prompt (`agent/prompt.md`)

| Now | After |
| --- | --- |
| "look up tags with find_tags, then always search with the one or two that fit best…" | "To find cards that do something, call find_cards with about, in the words cards use. Then call it again with the tags that fit as tags. For cards like a named card, use find_similar. Use find_tags and search_cards only when these can't say what you need." |
| "When asked which staples are missing, check all five jobs: search once for each…" | "When asked which staples are missing, call get_suggestions: each job says how many deck cards do it and its minimum. Then say which jobs are already covered, and recommend cards for the ones that are not." |
| "When the deck is full, keep it at 100 cards: as many cards to cut as to add." | From the trial: "When the deck is full, a card you recommend still has the role `add`. Keep the deck at 100 cards: name as many cards to cut, or say the owner should choose the cuts." |
| "Find cards for the deck with search_cards or get_suggestions." and the list of tools that give card text | Also name find_cards and find_similar. Built Jan 2, 2027 (step 6). The trial counts find_similar cards as found by a tag search |

Tool descriptions for `find_cards` and `find_similar`, and `get_suggestions` mentions the job counts. The prompt version changes with the file.

### 7. Smaller requests

What every AI call sends now, measured Jan 2, 2027 (characters; about 4 per token):

| Part | Now | Sent | Target |
| --- | --- | --- | --- |
| `prompt.md` | 9,563 (1,838 words, 54 rules) | Every call | 6,000 at most; as short as the trial allows |
| Tool descriptions and inputs (9 tools) | 7,159 | Every call | No more than now, with 11 tools |
| Answer format | 998 | Every call | The same |
| Deck brief | 4,096 for deck 58 | Every call | 3,000 or less |
| Tool results | Up to 8,000 each | Every later call, and they add up | Fewer calls, so less repeated |

So about 21,800 characters (about 5,500 tokens) go out before any tool result, typically 3 to 6 times per message. Cached input costs a twentieth as much on gpt-6.2-sol, and the start of each request is the same within a message, so much of the repeat is cheap already. The saving that matters most is fewer calls and fewer tool results carried along. For weaker models, a shorter prompt matters whatever it costs.

**The rule for the prompt:** a rule that code carries out or checks leaves the prompt. The prompt keeps what only the AI can do: judgement, tone and the shape of the answer.

| Section of `prompt.md` | Now | What leaves |
| --- | --- | --- |
| Facts | 1,994 | The find_tags and search workflow (`find_cards` does it); "ask for everything at once"; the Game Changer reminder (the page marks Game Changers). The legality and colour rule shortens to one line, since code sends back any card that breaks it |
| Judgement | 2,279 | The staples workflow (`get_suggestions` has the job counts). The rest is made shorter, with one sentence for each idea |
| Ideas and unfinished decks | 1,317 | "Never suggest more cards than there are open slots" and "Basic lands can't be tried" become checks in code, with notes; shorter wording for the rest |
| Shape of the answer | 1,896 | Shorter wording. The "Before and after:" line stays, since step 5 was skipped. The list of answer kinds keeps one line each |
| Style | 549 | Kept. Code already notes breaks, so no rule is added |
| What comes first, This conversation, Limits | 1,186 | Kept, with shorter wording |

**Tool descriptions:** one or two sentences each, with no examples that the input descriptions repeat. `find_tags` and `search_cards` say they are for searches `find_cards` can't do.

**Deck brief (`agent/context.py` `brief`):** basic lands become one line ("Basic lands: 12 Island, 10 Swamp"), and the type line is dropped for other lands. The deck figures stay as they are.

**Fewer calls:** `find_cards` and `get_suggestions` with job counts each do in one or two calls what took 2 to 5. The gate's result limit stays at 8,000, but `find_cards` gives text for its best 10 cards and names only for the rest.

**Built Jan 2, 2027**, measured on deck 58 with the captured request of one find_cards question:

| Part | Before | After |
| --- | --- | --- |
| `prompt.md` | 9,718 | 5,686 |
| Tool definitions (11 tools) | 10,497 | 6,868 |
| Deck brief | 4,096 | 2,388 |
| First AI call in all | 23,000 | 15,977 |

- The tools are sent to the AI without titles, and an input that may be left out is no longer also offered as null (`gate.Tool.schema`). The gate still checks each call against the full model.
- The deck brief lists cards under their type group, by name and cost. Full type lines are left to `get_deck_cards`. Single copies drop the "1x", lands drop their cost, and basic lands share one line.
- Rules left out of the prompt: legality and colours (code sends back such cards), "ask for everything at once", the Game Changer reminder, and the open-slots rule (the answer notes flag it). The basic-land rule moved into `try_changes`, whose refusal now says to give a land count.

**Checked by the trial** (step 9): input, cached and output tokens per answer, and AI calls per answer, before and after. The pass test must still hold.

### 8. Tests

| Where | What |
| --- | --- |
| `analysis/tests/test_search.py` | `like_oracle_id` (step 1) |
| `llm/tests/test_chat_tools.py` | `find_cards`: `about` gives tags, a tag preview and a word search; `tags` searches every tag chosen and ranks by tags held; the total when over 25; what each card says found it, evidence for names shown without text. `find_similar`: a card in and out of the deck, a card with no tags, a bad name, the filters. `get_suggestions`: `in_deck` and `minimum` on job categories only, a job with no minimum |
| `llm/tests/chat_fakes.py` | The fake analysis service answers `like_oracle_id` |
| Web app | `words.ts` for `find_cards`, `find_similar` and `like_card`; a Playwright check of the line under a card |

### 9. Trial (`scripts/chat-trial`)

- `checks.py` gains tool calls, AI calls and tokens (input, cached, output) per answer, and, with `--repeat`, how alike the repeats are: for each question, the cards to add that all repeats share out of all they name.
- Built Jan 2, 2027. The page has a "Per answer" table: tool calls, AI calls, input, cached and output tokens, and "Alike" (the cards to add every repeat names, out of all any repeat names), per question and on average. Each run also writes `trial-<time>.json` beside the page, with these figures only and no answers or deck cards, so two runs can be compared.
- Run deck 58 with `--repeat 3` before and after, on gpt-6.2-sol: about $1.70 each, so each run needs a fresh `spent.txt` or a higher limit. **Donovan runs it.**
- Pass if the pass test still holds, tool calls and input tokens per answer go down, and the repeats are more alike.
- The same run on gpt-6.1-terra shows whether the smaller prompt lets a cheaper model pass. It is the first step of the model comparison, not all of it.

## Limits

- **Still the AI's choice:** which tool to call, and which of the cards found to recommend. This plan makes the common paths fixed, not the whole answer.
- **Tag coverage:** `find_similar` and the tag searches depend on Scryfall's volunteer tags. New cards may have few tags at first, so `find_cards` always runs a word search as well.
- **Result size:** measured on live data, 40 tags plus 20 cards, or 25 names plus 10 cards with text, stays under the 8,000-character limit for one result. If one goes over, the gate drops whole cards from the end and says so.
- **Cards with only common tags:** `find_similar` for a card like Island, whose only weighted tag is `activated-ability` (9,266 cards), returns popular cards that merely share that tag. Left as it is on Jan 2, 2027: it is rare, and each card's `shares_tags` shows how loose the match is.
- **Words the lookup can't match:** "save mana" never finds `cost-reducer`. The tool description asks for words as cards write them ("costs less", "spells cost"). If the trial still misses tags, that is the case for embeddings.
- **Two more tools** in every request add about 300 tokens of descriptions, paid for by shorter descriptions of the others.
- **A rule removed can be missed.** The trial compares answers before and after. A rule comes back only if the trial shows it was needed, and then as a check in code where it can be.

## Order

1. `like_oracle_id` in `/search`, contracts, `scripts/gen.sh`, analysis tests
2. `find_cards`, `find_similar` and job counts in `get_suggestions`, with gateway tests
3. (Before and after by code: skipped)
4. Prompt and tool descriptions (step 6), then the smaller prompt, descriptions and brief (step 7)
5. Page words and Playwright
6. `bash scripts/test-all.sh`
7. Trial before and after, run by Donovan
8. Commit locally with explicit file paths. Donovan builds and deploys

## Decisions for Donovan

| Question | Proposal |
| --- | --- |
| Should code replace the AI's "Before and after" line, or only add one when it is missing? | Decided Jan 2, 2027: replace it. Later the same day step 5 was skipped, so the AI keeps writing the line |
| How many tags should `find_cards` search? | Decided Jan 2, 2027: code shows every tag that fits (up to 40), and searches every tag the AI picks. The AI narrows the list; code does not |
| Should `like_card` be its own tool? | Decided Jan 2, 2027: yes, `find_similar` |
| A `check_staples` tool, or job counts in `get_suggestions`? | Decided Jan 2, 2027: job counts in `get_suggestions`. Less work, one tool fewer, and the same cards as the deck page |
| How small should the prompt get? | Decided Jan 2, 2027: 6,000 characters at most, from 9,563, and as short as it can be while the trial still passes. Every rule has to earn its place |

## Out of scope

- Comparing models, and a Chat Completions option for the chat: a separate task, set aside on Jan 2, 2027.
- A router that picks a workflow before the agent starts (see "What is not changing").
- Embeddings: look again only if `find_cards` misses obvious cards in the trial.
