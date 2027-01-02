# Chat: cards only from searches

Dec 31, 2026. Built Jan 2, 2027 (steps 1 to 6 below) and deployed the same day with [chat-workflow-tools-plan.md](chat-workflow-tools-plan.md); the trial passed. Results and what is left: [chat-card-tools-post-mortem.md](chat-card-tools-post-mortem.md). Builds on [chat-design.md](../chat-design.md), which now describes it under "Where did the card come from?".

**Left:** running the paid trial (step 7), and going live. Both are Donovan's to do.

**The trial, updated Jan 2, 2027.** `scripts/chat-trial` now asks the gateway's own agent (`llm.agent.loop.ask`): the same prompt, nine tools, gate and answer checks as the app. The old prototype agent and its `prompt.md` are gone. The deck analysis runs in the script's own process (`agent.LocalAnalysis`, the same code as deck-analysis-service), so it tests the code in the checkout, not the running app. It reads the database only, keeps no conversation history, and the spending guard still holds what each AI call could cost. It asks the 14 questions plus two about what cards do ("Which other cards do what X does?", "What cards would work well with the commander's abilities?"), on `LLM_CHAT_MODEL` (or `LLM_DEEP_MODEL` while that is still set). The page and the console say whether it passed, where the outside cards came from, how many `search_cards`, `find_tags` and `get_cards` calls were made, and how many cards no search found were sent back and how many stayed. "Before" figures are the trial results from before this change in `data/chat-trial/`; the old behaviour can't be run again.

From the repository root, in a container on the Compose network (the host Python has none of the packages):

```
MSYS_NO_PATHCONV=1 docker run --rm --network mtg-deck-visualiser_default -v "$(pwd -W):/repo" -w /repo/scripts/chat-trial \
  -e TRIAL_DB_HOST=db python:3.12-slim sh -c "pip install -q -r requirements.txt -r ../../services/deck-analysis-service/requirements.txt \
  && python run.py --deck 58 --dry-run"
```

Leave out `--dry-run` for the paid run (it stops itself at `--limit`, at most $2 over all runs). Its tests are in `test_trial.py`, on a test database (its docstring has the command).

**Built differently:** the tag lookup leaves out `cycle-*`, `*-errata` and `unprinted-*` tags by a list in `analysis/oracle_tags.py`, not in `config/rules/`, because a file there changes the rules version and so every stored analysis. It matches words by their start (so "ramp" does not find "trample"). Cards on the owner's trial list count as named in the question. Adding `not_found` to the problem enum renamed the Go constants of `ResolvedRefStatus` (`commonapi.ResolvedRefStatusResolved` and so on), because oapi-codegen prefixes enum values that clash.

## Goal

Every card the chat suggests that is not already in the deck must come from a tool that searched the card pool. The search is recorded with the card, so the owner can see how it was found. The model ranks and explains cards that tools gave it. It never picks a card from memory.

## Today

The live chats (13 messages, Dec 2026) show the model choosing cards itself:

| Tool | Calls |
| --- | --- |
| `get_cards` (look up named cards) | 21 |
| `get_deck_report` | 4 |
| `try_changes` | 2 |
| `get_deck_cards` | 1 |
| `search_cards` | 1 |

Questions such as "other cards that help me save mana on Elixir and Rings" were answered with cards the model recalled, then looked up with `get_cards`. The checks in `agent/check.py` do not stop this:

- The "read it first" rule (prompt line 10) is met by `get_cards`, so a recalled card passes once its text has been fetched.
- `correction()` goes further and sends the AI the text of any card it had not read, which helps a recalled card through.
- The stored card (`ChatCard`) says whether it was read (`checked`), never how it was found.

`search_cards` cannot express most such questions anyway. It filters by every word in the text, the type line, mana value, one of 7 jobs and the app's own themes. It cannot filter by Scryfall oracle tags, although every candidate already carries them (`analysis/cards.py:23`).

## Where a card may come from

| Source | Counts as evidence | Why |
| --- | --- | --- |
| The deck (main board, maybe board, commander) | Yes | It is the owner's own list |
| The owner's question names it | Yes | The owner chose it |
| `search_cards` result | Yes | Searched with recorded filters |
| `get_suggestions` result | Yes | Picked by the engine |
| `find_combos` result | Yes | From Commander Spellbook data |
| An earlier answer in the same chat, with evidence | Yes | Its evidence was stored then |
| `get_cards` by name | **No** | It reads a card the model already chose. It stays for reading the deck's cards and the cards above |
| Only named in the answer text | **No** | Same as a mention with no source |

Cards in the deck need no search. The rule covers `add` and any `mention` of a card from outside the deck.

## Changes

### 1. Oracle tags in `/search` (deck analysis service)

| File | Change |
| --- | --- |
| `contracts/common.yaml` `CardSearchRequest` | Add `oracle_tags: [string]` (a card matches if it has at least one of them, up to 5) |
| `analysis/search.py` `matches()` | `if request.oracle_tags and not set(request.oracle_tags) & card.oracle_tags: return False` |
| `analysis/search.py` `search()` | Unknown tags raise `SearchError` with up to 5 close tags (by slug, label and description), the way an unknown theme lists the themes |
| `analysis/tests/test_search.py` | A tag filter, two tags as OR, an unknown tag with close matches |

Optionally, the text filter gets phrases in quotes (`"create a 1/1"`) and `any_words` for OR. Only add these if the trial shows the model needs them.

### 2. Finding the right tag

There are 4,617 tags. The model can't know their names, so it gets a tool to look them up:

| Piece | Change |
| --- | --- |
| Deck analysis service | `GET /oracle-tags?q=<words>`: the best 10 tags whose slug, label or description holds the words, each with description and card count. Read from `card.oracle_tags` and `card.card_oracle_tags`. Cached until the card data changes |
| Contract | The endpoint and an `OracleTag` schema in `deck-analysis-service.yaml` and `common.yaml` |
| Chat tool `find_tags` (`agent/tools/cards.py`) | Inputs: `words`. Returns the tags. It does not count as evidence; only the search that uses the tags does |

Examples from the live chats, checked against the database:

| Question | Tag | Cards |
| --- | --- | --- |
| save mana on activated abilities | `cost-reducer-activated-ability` | 24 |
| ways to make 1/1s | `repeatable-creature-tokens` + text `1/1` | 1,538 |
| what works with Rings of Brighthearth | `copy-ability` | 50 |
| better ramp | `ramp`, `mana-rock`, `land-ramp` | 583 / 110 / 502 |

Tags with little meaning for a search (`cycle-*`, `*-errata`, `unprinted-token`) can be left out of `find_tags` by a short list in `config/rules/`, if the trial shows they get in the way.

### 3. Recording evidence (`agent/gate.py`, chat tools)

- `Run` gains `found: dict[str, Evidence]`, keyed by oracle id. `Evidence` holds the tool, its inputs as the gate passed them, and the position in the result.
- `search_cards`, `get_suggestions` and `find_combos` add every card they return. The first source wins, because it is the one the model saw first.
- At the start of a message, `found` is filled from the cards of earlier answers in the same chat that carry evidence, and from the cards named in the question (`names_in_text` on the question).
- Deck cards need no entry: `run.in_deck` already holds them.

### 4. The evidence rule (`agent/check.py`)

- A new problem, `not_found`: "no search found this card". It applies to an `add`, or a `mention` of a card outside the deck, whose oracle id is in neither `run.in_deck` nor `run.found`.
- `correction()` sends `not_found` back to the AI with this instruction: find the card with `search_cards` or `get_suggestions`, or drop it. It no longer sends texts for cards outside the deck that have no evidence, because that is what let recalled cards through. Texts are still sent for deck cards and for cards that have evidence.
- `finish()` keeps the problem on any card still unsupported. The page already blocks trying a card with a problem.
- `_notes()` records how many cards were dropped or left unsupported, for judging the prompt.

### 5. Storing and showing evidence

| Place | Change |
| --- | --- |
| `contracts/common.yaml` `ChatCard` | Add `found_by` (`deck`, `question`, `search`, `suggestions`, `combos`, `earlier_answer`) and `search` (the filters used, for `search`). Add `not_found` to the `problem` enum |
| `llm.chat_messages.cards` | No migration: it is jsonb. Old answers have no `found_by` and show as before |
| `components/chat/words.ts` | Words for each source, e.g. "Found by a search: tag cost-reducer-activated-ability, mana value up to 3", and for `not_found` |
| `components/chat/Message.tsx` | Show the line under each card from outside the deck |
| `mock/server.mjs` | A sample answer with `found_by` and one `not_found` card |
| Playwright `tests/` | The source line shows; a `not_found` card can't be tried |

### 6. Prompt (`agent/prompt.md`)

- Replace line 10 with two rules. Find cards for the deck with `search_cards` or `get_suggestions` and never name a card from outside the deck that no tool gave you. Read a card's text before you describe it.
- Add one line on `find_tags`: look up the tag first when the question is about what cards do.
- Tool descriptions: `search_cards` names `oracle_tags`; `get_cards` says it reads cards and does not find new ones.
- The prompt version changes with the file (`loop.py` `_prompt_version()`).

### 7. Paid trial (`scripts/chat-trial`)

- `checks.py` gains: every outside card has evidence, the number of `search_cards` and `find_tags` calls, and the number of `not_found` problems before and after correction.
- Run the 14 questions before and after the change, on the chat model, **only with Donovan's OK**: it costs money.
- Pass if no final answer has a `not_found` card, and the answers to the open-ended questions name cards found by tag searches.

## Limits

- **New sets:** Scryfall volunteers tag new cards over time, so the newest cards may have few tags at first. The text, type and mana value filters still find them.
- **Tool budget:** finding a tag and then searching costs two tool calls out of 10 per message. If the trial shows the budget runs out, raise `tool_calls` in `llm.yaml`, or let `search_cards` take tag words directly.
- **Still the model's choice:** the model still chooses which filters to search with and how to rank what comes back. This plan makes every card traceable to a search. The search itself is still the model's choice.

## Order

1. `/search` tag filter, `/oracle-tags`, contracts, `scripts/gen.sh`, analysis tests
2. `find_tags` tool and evidence recording, with gateway tests
3. The evidence rule in `check.py`, with its tests (fake AI)
4. Contract fields, the page, mock, Playwright
5. Prompt
6. `bash scripts/test-all.sh`
7. Paid trial, with Donovan's OK
8. Commit locally with explicit file paths. Go live only with his OK (`docker compose up -d --build`)

## Out of scope

- Embeddings or a vector database. Look again only if tag and text searches miss obvious cards in the trial.
- The deep review: being removed ([remove-deep-review-plan.md](../remove-deep-review-plan.md)).
- Engine suggestions and their AI explanations: already chosen by code and checked against the deck and the suggestion list (`llm/reasons.py`).
