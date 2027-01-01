# Chat: workflow tools

Jan 2, 2027. Plan, not built. Builds on [chat-card-search-plan.md](chat-card-search-plan.md) and [chat-design.md](chat-design.md).

## Goal

The steps a good answer always needs run in code, not on the AI's memory of the prompt. The AI still reads the question, picks tools and writes the answer. A few new tools each run a fixed sequence inside one call, and code adds the before and after figures itself. The same deck and question should get the same cards more often, with fewer tool calls, and the approach should hold up with weaker models.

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

### 1. `like_card` in `/search` (deck analysis service)

Cards that share the most rare oracle tags with a named card. Each shared tag counts `ln(cards in the pool / cards with that tag)`, so `theft-cast` (217 cards) counts far more than `single-target-instant-sorcery` (4,725).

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

One call for "cards that do X" and "cards like X".

| Input | |
| --- | --- |
| `about` | A few words on what the cards do, e.g. "cast spells you don't own". Optional when `like_card` is given |
| `like_card` | A card name, in the deck or not |
| `job`, `card_type`, `min_mana_value`, `max_mana_value` | As in `search_cards` |

Inside, always in this order, all within the one call:
1. `like_card`: a `like_oracle_id` search.
2. `about`: the tag lookup, then one search for each of the best 3 tags, then one search by the words. Several searches, not one with 3 tags, so the AI sees which tag found what and code doesn't have to judge which tag fits. The tag ranking is not reliable enough for that ("save mana" ranks `phyrexian-mana-ability` first).
3. Results are merged with each card once, by the first search that found it, up to 15, with the card text. Each card says what found it (`"found_by": "tag theft-cast"`, `"like Memory Plunder, shares 7 tags"`, `"words"`).

Evidence: each card is recorded with the inner search's filters, e.g. `{"oracle_tags": ["theft-cast"]}` or `{"like_card": "Memory Plunder"}`. The page then says "Found by a search: tag theft-cast" or "Found by a search: cards like Memory Plunder" (`components/chat/words.ts` `filtersText` learns `like_card`).

Cost: one tool call instead of two to four. The searches inside use the same prepared deck, which `search.py` keeps for 120 seconds, so they are quick.

`find_tags` and `search_cards` stay, for searches that don't fit.

### 3. `check_staples` (chat tool, `agent/tools/deck.py`)

No inputs. For each of the five jobs (ramp, card_advantage, removal, board_wipes, protection):
- how many deck cards do it, with their names (from `catalogue.jobs_of`, as `get_deck_cards` does), and the health check for it where there is one;
- the 5 most played cards for the job that the deck lacks (`search` with `job` and `most_played_first`), with their text.

Every card it shows is recorded as found by that search. One call instead of five, and the same every time.

### 4. Before and after by code (`agent/check.py`, `agent/worker.py`)

After the final answer, if it has cards to add or cut and no `try_changes` ran with exactly those cards (`matches_answer` is false or there are no changes), code runs the what-if with the answer's cards. This is one analysis call and no AI call.
- The What if panel then shows the right figures for the answer.
- Code writes the "Before and after:" line from those figures and adds it to the end of `text`, in place of any the AI wrote. The AI's own line is dropped, because it could disagree with the figures.
- Cards with a problem are left out of the what-if. If the what-if is refused, nothing is added and a note records it.

The prompt keeps asking for `try_changes` before the AI says what a change does. The AI still needs the figures to write about them; code only makes the last line right.

### 5. Prompt (`agent/prompt.md`)

| Now | After |
| --- | --- |
| "look up tags with find_tags, then always search with the one or two that fit best…" | "To find cards that do something, or cards like a card, use find_cards. Use find_tags and search_cards only when find_cards can't say what you need." |
| "When asked which staples are missing, check all five jobs: search once for each…" | "When asked which staples are missing, use check_staples, then say which jobs are covered and recommend cards for the ones that are not." |
| "Then one line that starts "Before and after:" with bracket, power and synergy." | Removed. The app adds it |
| (none) | From the trial: "When the deck is full, a card to add still has the role add. Name as many cards to cut, or say the owner should choose the cuts." |

Tool descriptions for `find_cards` and `check_staples`. The prompt version changes with the file.

### 6. Tests

| Where | What |
| --- | --- |
| `analysis/tests/test_search.py` | `like_oracle_id` (step 1) |
| `llm/tests/test_chat_tools.py` | `find_cards`: the order inside, merging, what each card says found it, evidence per inner search, `like_card` for a card in and out of the deck, a bad name. `check_staples`: all five jobs, deck cards counted, evidence |
| `llm/tests/test_chat_check.py` | The before and after line added by code, the AI's own line replaced, a refused what-if |
| `llm/tests/chat_fakes.py` | The fake analysis service answers `like_oracle_id` |
| Web app | `words.ts` for `find_cards`, `check_staples` and `like_card`; a Playwright check of the line under a card |

### 7. Trial (`scripts/chat-trial`)

- `checks.py` gains tool calls per answer, and, with `--repeat`, how alike the repeats are: for each question, the cards to add that all repeats share out of all they name.
- Run deck 58 with `--repeat 3` before and after, on gpt-6.2-sol: about $1.70 each, so each run needs a fresh `spent.txt` or a higher limit. **Donovan runs it.**
- Pass if the pass test still holds, tool calls per answer go down, and the repeats are more alike.

## Limits

- **Still the AI's choice:** which tool to call, and which of the cards found to recommend. This plan makes the common paths fixed, not the whole answer.
- **Tag coverage:** `like_card` and the tag searches depend on Scryfall's volunteer tags. New cards may have few tags at first, so `find_cards` always runs a word search as well.
- **Result size:** `find_cards` can return 15 cards with text, near the 8,000-character limit for one result. The gate already drops whole cards from the end and says so.
- **Two more tools** in every request add about 300 tokens of descriptions.

## Order

1. `like_oracle_id` in `/search`, contracts, `scripts/gen.sh`, analysis tests
2. `find_cards` and `check_staples`, with gateway tests
3. Before and after by code, with tests
4. Prompt and tool descriptions
5. Page words and Playwright
6. `bash scripts/test-all.sh`
7. Trial before and after, run by Donovan
8. Commit locally with explicit file paths. Donovan builds and deploys

## Decisions for Donovan

| Question | Proposal |
| --- | --- |
| Should code replace the AI's "Before and after" line, or only add one when it is missing? | Replace it: the figures then always match the What if panel |
| How many tags should `find_cards` search? | 3, and a word search. Fewer misses good cards; more fills the result |
| Should `like_card` be its own tool? | No: an input of `find_cards`, so the AI has one tool for finding cards |

## Out of scope

- Comparing models, and a Chat Completions option for the chat: a separate task, set aside on Jan 2, 2027.
- A router that picks a workflow before the agent starts (see "What is not changing").
- Embeddings: look again only if `find_cards` misses obvious cards in the trial.
