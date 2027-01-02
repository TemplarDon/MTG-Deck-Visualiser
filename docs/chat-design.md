# How the deck chat works

How the deck chat in `ai-gateway-service` works. Live since Dec 27, 2026. The [chat plan](archive/mvp4-chat-plan.md) says what the chat is for and why it was built this way.

## In short

- The agent is a package, `llm/agent/`, inside the existing gateway. No new service or container.
- A chat message is a database row. A chat worker thread picks it up, runs the agent and saves the answer.
- The hub fixes the deck. The AI never sees a deck number, and no tool accepts one.
- Tools only read. Deck work goes to `deck-analysis-service`; card text comes from the card tables.
- Chat is kept separate from the `llm.jobs` queue (Donovan, Dec 27, 2026). See "Why not the job queue".

## Where it fits

```mermaid
flowchart LR
  W[Chat tab] --> H[Hub]
  H -->|deck, version, question| A
  subgraph GW[ai-gateway-service]
    A[Chat API] --> T[(llm.chat_messages)]
    T --> R[Chat worker]
    R --> L[Agent loop]
    L --> G[Tool gate]
    J[Existing worker: card checks, reviews, notes]
  end
  L <--> O[OpenAI Responses API]
  G --> D[(Card tables)]
  G --> S[deck-analysis-service]
```

The existing worker, its AI client and its features are not changed.

## One message, from start to finish

```mermaid
sequenceDiagram
  participant H as Hub
  participant A as Chat API
  participant DB as Database
  participant W as Chat worker
  participant AI as OpenAI
  participant S as Analysis
  H->>A: question + deck scope
  A->>DB: check limits, save message (queued)
  A-->>H: 202
  W->>DB: claim (running)
  W->>S: read the deck's analysis
  loop up to 8 AI calls
    W->>AI: instructions, deck, history, question
    AI-->>W: tool calls, or an answer
    W->>S: run tools through the gate
    W->>DB: save step and tokens
  end
  W->>W: check the answer
  W->>DB: save answer (done)
  H->>A: poll every second
```

1. **The hub** reads the deck from the page address, makes sure its analysis is current, and sends the question with the scope.
2. **The API** checks the limits and saves the message in one transaction.
3. **The worker** claims it and loads the analysis for that exact deck version. If it is out of date, the message fails with "Reload the deck and try again" before any AI call.
4. **The loop** runs until there is an answer or a limit is reached. Each step is saved as it happens, so the page can show it.
5. **The check** looks at the answer, which is then saved with any notes.

## Package layout

| File | Job |
| --- | --- |
| `agent/prompt.md` | The system prompt, moved from `scripts/chat-trial/` |
| `agent/scope.py` | `Scope`: the deck, version, intent and trial list for one message. Cannot be changed after it is made |
| `agent/context.py` | The deck brief and the history sent to the AI |
| `agent/answer.py` | The answer format |
| `agent/deck_change.py` | Notices that the list changed between two questions, and puts it into words |
| `agent/memory.py`, `agent/memory.md` | The format of the notes on older turns, and the prompt that writes them |
| `agent/cards.py` | Card texts, rulings and combos from the card tables, read-only |
| `agent/catalogue.py` | Names of jobs and themes, from the Engine's rules files |
| `agent/limits.py` | The limits, from `config/rules/llm.yaml` |
| `agent/names.py` | Card name to card, and close names for a wrong one |
| `agent/analysis_client.py` | Calls to `deck-analysis-service`. Bound to one deck version when created |
| `agent/gate.py` | Runs a tool: counts, times, shortens and records it |
| `agent/tools/cards.py`, `agent/tools/deck.py` | The nine tools |
| `agent/loop.py` | The only file that imports Pydantic AI. Question in, result out |
| `agent/check.py` | Checks on the answer, and the card data added to it |
| `agent/store.py` | Reads and writes chats, messages and limits |
| `agent/worker.py` | Claims messages and handles failures |
| `agent/api.py` | The endpoints, added to `llm/app.py` |

Tools, checks and storage are plain Python, so the SDK can be replaced by rewriting `loop.py`.

## Scope: how the AI stays on one deck

```python
@dataclass(frozen=True)
class Scope:
    message_id: int
    deck_id: int
    deck_version_id: int
    decklist_hash: str
    deck_name: str
    intent: Intent              # target bracket and the other answers
    extra_turn_threshold: int
    trial_add: tuple[str, ...]  # the owner's trial list
    trial_cut: tuple[str, ...]
```

- The hub is the only source of these values.
- `analysis_client` is created from the scope and has no way to ask for another version.
- Tool inputs are card names, words, ranges and fixed choices. None is a number for a deck, version or conversation.
- Every chat query filters on both `deck_id` and `chat_id`, so a conversation number from another deck returns 404.
- Tests search everything sent to the AI for the deck and version numbers and fail if one appears.

## What the AI receives

| Order | Part | Changes |
| --- | --- | --- |
| 1 | System prompt and tool list | Only with a release |
| 2 | Deck brief: names, costs, types, figures, open slots | With the deck |
| 3 | Notes on the older turns, then the latest finished turns in full | Each message; the notes every 5 turns |
| 4 | Trial list, if any, then the question | Each message |

Parts that change least come first, so OpenAI can charge the cached price for them. History is rebuilt from our own rows, leaves out old tool results and failed messages.

**Open slots** are 100 minus the cards in the deck. Above zero, the brief says "This deck is unfinished: N slots are open", and the prompt's rules for unfinished decks apply.

**Prompt version** is a short hash of `prompt.md` and the tool descriptions, made at startup. It is saved with each answer, so nobody has to remember to raise a number.

## Tools

Every tool goes through the gate, which returns either data or one of `not_found`, `bad_input`, `unavailable`, `limit_reached`.

| Tool | Source | New work |
| --- | --- | --- |
| `search_cards` | `POST /analysis/{version}/search` | New endpoint. Leaves out off-colour, illegal and already included cards itself. Ranks by theme fit, or by popularity for finding staples. Filters by Scryfall oracle tags too (`oracle_tags`, any of up to 5) |
| `find_tags` | `GET /oracle-tags?q=` | The 10 oracle tags that best match a few words, with card counts. Finds no cards itself |
| `get_cards` | Card tables | Query from the trial. Reads cards; it does not count as finding one |
| `find_combos` | Card tables | New query |
| `get_deck_cards` | The loaded analysis, plus card text | New filter |
| `get_deck_report` | The loaded analysis, and the stored AI summary | From the trial, plus the summary. Never starts a new summary |
| `get_card_role` | The loaded analysis, and stored notes | New |
| `get_suggestions` | `GET /analysis/{version}/suggestions/engine` | Shorten the result |
| `try_changes` | `POST /analysis/{version}/what-if` | Up to 40 cards. Says which rule moved the bracket |

- The analysis is read once per message and kept in memory. Tools that use it make no more calls.
- `try_changes` needs the bracket rules on both sides, so `DeckMeasures` in `common.yaml` gains an optional `bracket_reasons`.
- Card names are kept in memory and reloaded when the card data changes.
- "Which staples am I missing?" is answered by searching once for each job (ramp, draw, removal, board wipes, protection), so it no longer returns only ramp. These searches put the most played first: ranked by theme fit, plain staples were often outside the 15 results.
- **Known limit:** `try_changes` can't add more of a basic land the deck already has, because the what-if endpoint refuses a card that is in the deck. The prompt tells the AI to name a land count instead.
- On the full card data the first search took 3 to 4 seconds and later ones about 0.1, because the last deck is kept for two minutes.

## The loop

| Limit | Value | At the limit |
| --- | --- | --- |
| AI calls | 8 | No tools on the last call, so it answers |
| Tool calls | 10 | Tools are taken away |
| Input tokens, whole message | 60,000 to start | Tools are taken away |
| Output per AI call | 2,500 tokens | The answer is cut off, and the message fails |
| One tool | 10 seconds | `unavailable`, and the AI carries on |
| One tool result | 8,000 characters | Cut short, and the AI is told |
| Whole message | 90 seconds | The message fails, and the question is kept |

- **One event loop per message.** The worker thread uses `asyncio.run`, and creates and closes the OpenAI client inside it. A client cannot safely be shared between event loops.
- **No automatic retries,** in the SDK or the OpenAI client (`max_retries=0`).
- **Token log.** Every AI response is written to `llm.usage` when it arrives, not at the end, so a later failure loses nothing. A call cut off by the deadline may be charged by OpenAI without giving us a count; it is logged with zero tokens and still counts as a message.
- **Stop** sets a flag on the row. The loop reads it before each AI call and each tool.
- **Not stored at OpenAI:** `openai_store` is false on every request.

## Checking the answer

| Check | What happens |
| --- | --- |
| A card from outside the deck that no search found (`not_found`) | Sent back once, without its text, asking for a search or for the card to go. After that it is marked and can't be tried. See "Where did the card come from?" |
| A card was not looked up when it should have been | Sent back once, if an AI call is left. After that it is shown as "Not checked". See "Was the card looked up?" |
| A name in `cards` is not a real card | Sent back once with close names. After that it is shown without a picture, marked "Not a known card" |
| An `add` card is off-colour, not legal or already in the deck, or a `cut` card is not in the deck | Sent back once. After that it is marked on the page |
| A figure is not in anything the AI was given | Logged with the message, not shown. It may be a harmless sum |
| Style: length, headings, swaps, tool names in `text` | Logged, to judge prompt changes |

- If the corrected answer can't be had (the AI service fails, the deadline passes, or the format breaks), the first answer is kept and marked.
- Card names found only in `text` must be written with capitals and have two or more words, so "card draw" in a sentence is not taken for a card.
- The answer is never thrown away for failing a check. It was paid for, and a marked answer is more use than an error.
- The What if panel uses the saved `try_changes` result, never figures from the AI's text.

### Was the card looked up?

The gate keeps a list of the cards whose rules text the AI was given in this message. Code fills it from the results of `get_cards`, `search_cards`, `get_deck_cards` and `get_card_role`. The deck brief, reports and suggestions show only names and figures, so they don't count.

Then each card in the answer's `cards` list is compared with it:

| Card in the answer | Rule |
| --- | --- |
| Not in the deck | Text must have been given |
| Has a `reason` | Text must have been given |
| In the deck, `mention` without a reason | No check needed |

When text is missing, code fetches it and sends it back with "Correct your answer if this changes it". That takes one AI call, where asking the AI to look it up itself takes two.

**What it can't do:** it proves the AI was given the text, not that it read it correctly. A card named in `text` but left out of `cards` is found only if its name has two or more words. Code then adds it as a `mention`.

### Where did the card come from?

Built Jan 2, 2027 from [chat-card-search-plan.md](archive/chat-card-search-plan.md) and [chat-workflow-tools-plan.md](archive/chat-workflow-tools-plan.md). The AI ranks and explains cards that tools gave it; it never adds a card from memory.

The gate keeps `Run.found`: for each card a finder returned, the tool, its inputs and the position in the result. Only cards still in the result after shortening count. The first source wins.

| Source | `found_by` | Counts |
| --- | --- | --- |
| In the deck | `deck` | Always |
| Named in the question (two or more capitalised words) or on the trial list | `question` | Yes |
| `search_cards`, `find_cards`, `find_similar` | `search`, with the filters in `search`: the tags a `find_cards` card holds, or `like_card` for `find_similar` | Yes |
| `get_suggestions` (the cards it showed) | `suggestions` | Yes |
| `find_combos` (missing pieces) | `combos` | Yes |
| An earlier answer in this chat that had a `found_by` | `earlier_answer` | Yes. Only turns not yet folded into the notes |
| `get_cards`, or only named in the answer | none | No: `not_found` |

An `add`, or a `mention` of a card outside the deck, with no source gets `not_found`. Other problems (off-colour, not legal, in the deck) come first. `correction()` sends card texts only for deck cards and cards with a source, because sending the text of a recalled card is what used to let it through. The message notes say how many such cards were left out after correction and how many stayed.

The tag lookup ranks by how many of the words are in the tag's slug, label or description, whole words in the slug first, then the shorter name, then the card count. Tags about printings (`cycle-*`, `*-errata`, `unprinted-*`) are left out of the lookup but still work in a search.

## The answer format

Donovan's proposal, Dec 27, 2026: the AI answers in a fixed JSON format, with the text and the cards apart. OpenAI holds the AI to the format (a strict JSON schema), so code doesn't have to find cards in the text.

**What the AI writes:**

```json
{
  "text": "Fix early ramp. The app counts 8 ramp cards, but Path to Exile usually helps an opponent.",
  "cards": [
    { "name": "Mind Stone", "role": "add", "reason": "Ramps on turn two and can be traded for a card later." },
    { "name": "Seize the Spoils", "role": "cut", "reason": "Its Treasure gives mana only once." },
    { "name": "Path to Exile", "role": "mention", "reason": null }
  ]
}
```

| Field | Rule |
| --- | --- |
| `text` | The answer itself, in paragraphs and simple lists. Reasons for single cards go in `cards`, not here |
| `cards` | A list, because the number of cards varies. Every card named in the answer, once, best first |
| `role` | `add`, `cut`, `keep` or `mention` |
| `reason` | One sentence. Empty only for a `mention` |

**What code adds to each card** before saving: `oracle_id`, pictures, whether it is in the deck, legal, in the deck's colours, a Game Changer and checked, and how it was found (`found_by`, `search`). The AI never supplies these. The page shows how each card from outside the deck was found, e.g. "Found by a search: tag copy-ability, mana value up to 3".

**What the page shows:** the text, then the cards grouped as Cards to add, Cards to cut and Cards to keep, each with its reason. Hovering a card shows its picture and clicking opens its details. A name in the text that is also in `cards` gets the same hover and click.

**Before and after figures** come from the last `try_changes` result, saved in `changes`. If its cards are not the same as the answer's `add` and `cut` cards, the page says the figures are for a different set of changes.

What this makes simpler:

- Cards to add and to cut are separate by format, so the AI can't present them as swaps in a list.
- One-word names such as Lembas are always recognised.
- Code can check roles: an `add` must not be in the deck, and a `cut` or `keep` must be.
- The prompt loses its rules on bold names and list layout.

**If the format is broken** (for example, cut off by the output limit), it is sent back once. If it is broken again, the message fails. This has its own one try, apart from the lookup check, so one can't use up the other's.

**History** sends old answers back as their text and a short line of cards by role, not as JSON.

**Tested on Dec 27, 2026** against a fake AI server: the format works together with tools, on the last call without tools, and with one correction. Sol has not been tried with it. The prompt has to change for it, so the 14 questions need another paid run.

## When the deck changes

- Each conversation keeps the list and main figures from its last question (`chats.deck_state`). When a new question finds another list, the worker saves the difference with that question (`chat_messages.deck_change`), and the page shows it above.
- The AI gets it in the same place, in square brackets. It stays there in later messages, and is passed to the notes when that turn is folded in.
- It is written by code, so it costs nothing. An import of the same list makes no note, and neither do new figures for the same list.
- If the question that met the change fails, the note moves on to the next one, so the AI never misses it.
- Several imports between two questions give one note with the total difference.

## Memory of a long conversation

| | |
| --- | --- |
| When | After an answer is saved, once 10 finished turns are not in the notes yet. All but the latest 5 are folded in, so it then happens every 5 turns |
| What is kept | Goals, the owner's wishes and limits, decisions, open ideas, and what was worked out about the deck. Up to about 250 words. Wishes and limits are kept until the owner takes them back |
| What is left out | The app's figures, because the current ones are always sent |
| Card reasons | Given to the notes, as the chat doesn't get old reasons again |
| Model | `LLM_SUMMARY_MODEL` (Terra today), one AI call. Logged under the message that caused it, so it doesn't use up a message |
| If it fails | The turns stay as they are, up to 20 of them, and it is tried after the next answer |
| Where | `chats.memory`, with the last message it covers. Every message stays in the database, so the page still shows the whole conversation |

Notes belong to one conversation; another conversation on the same deck doesn't get them. `recent_turns` and `compact_at_turns` are in `config/rules/llm.yaml`. While notes are being made, the next question waits a few seconds.

## Storage

`00018_chat.sql`:

```sql
CREATE TABLE llm.chats (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  deck_id    bigint NOT NULL,
  title      text NOT NULL,                 -- from the first question
  deck_state jsonb,                         -- the list and figures at the last question
  memory     jsonb,                         -- notes on the older turns
  memory_through bigint NOT NULL DEFAULT 0, -- the last message they cover
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chats_deck ON llm.chats (deck_id, updated_at DESC);

CREATE TABLE llm.chat_messages (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id         bigint NOT NULL REFERENCES llm.chats(id) ON DELETE CASCADE,
  deck_id         bigint NOT NULL,
  deck_version_id bigint NOT NULL,
  scope           jsonb NOT NULL,
  question        text NOT NULL,
  deck_change     jsonb,                         -- how the deck changed since the question before
  status          text NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed', 'stopped')),
  stop_requested  boolean NOT NULL DEFAULT false,
  steps           jsonb NOT NULL DEFAULT '[]',   -- tool, inputs, outcome, seconds
  answer          text,                          -- the "text" the AI wrote
  cards           jsonb NOT NULL DEFAULT '[]',   -- the AI's name, role and reason, with card data added by code
  notes           jsonb NOT NULL DEFAULT '[]',   -- what the checks found
  changes         jsonb,                         -- last try_changes: added, cut, before, after
  error           text,                          -- a plain sentence for the page
  model           text,
  prompt_version  text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX chat_messages_chat ON llm.chat_messages (chat_id, id);
CREATE UNIQUE INDEX chat_one_at_a_time ON llm.chat_messages (deck_id) WHERE status IN ('queued', 'running');

ALTER TABLE llm.usage ADD COLUMN chat_message_id bigint;   -- no foreign key: usage outlives a deleted chat
```

It also grants both tables to `llm_rw` and adds `chat` to the allowed usage purposes, which are listed in `types.py` and `usage.py` too.

- The unique index makes the database enforce one message in progress per deck, also when two people send at once.
- **Counting messages:** different `chat_message_id` values in `llm.usage` this UTC day or month, plus messages still queued or running. A message that failed before its first AI call is free. Counting and saving share a lock, so two people can't both take the last one.
- **Deleting a deck:** `/purge` gains an optional `deck_ids`, and the hub sends the deck's number.
- **Backups:** the daily backup includes the `llm` tables, so a deleted conversation stays in older backup files.

### Why not the job queue

The plan first put chat messages in `llm.jobs`. The code shows that queue is built for work that is safe to repeat:

| `llm.jobs` today | What chat needs |
| --- | --- |
| Tries a failed or stuck job up to 3 times | Never repeats, because each try costs money |
| `claim_next` takes any kind of job | Its own worker |
| A stuck job waits 15 minutes | Known within 3 minutes |
| Cleared by deck version | Kept across versions of a deck |

Using it would mean exceptions in the worker, the claim, the clean-up and the purge, each a risk to features that work. With the message row as its own queue, `llm.jobs` stays as it is and each message has one status, not two.

## The worker

- One thread, one message at a time. Trial answers took about 8 seconds, so a second person waits briefly and the page says so. The claim uses `SKIP LOCKED`, so more threads can be added later.
- It looks for work every half second.

| Situation | Result |
| --- | --- |
| The gateway restarts during a message | At startup, `running` becomes `failed`: "Interrupted. Try again." It is not rerun |
| The gateway restarts with a message queued | It runs, unless it is more than 10 minutes old. Then it fails, so old questions don't run unexpectedly |
| Running for more than 3 minutes | `failed` |
| The deck or conversation is deleted during a message | The run ends at the next step, and nothing is saved but the token log |
| OpenAI refuses or is down | `failed`, with a plain sentence. The provider's own text goes only to the log, with the key removed |

A paid answer that can't be saved is tried again up to three times over about 14 seconds. Trouble saving steps or tokens is logged and does not end the message.

This assumes one gateway container, as today. Two would mark each other's messages as interrupted.

## Endpoints

The gateway's are internal and called only by the hub, which offers the same paths to the page under `/api/v1`. In `contracts/ai-gateway-service.yaml` and `contracts/hub-api-server.yaml`; the shapes they share are in `common.yaml`.

| Call | Does |
| --- | --- |
| `GET /decks/{deck_id}/chats` | Conversations, whether chat is on, and messages left |
| `POST /decks/{deck_id}/chats` | Starts a conversation with its first question |
| `GET /decks/{deck_id}/chats/{chat_id}` | Messages with their steps. Polled while one is in progress |
| `POST /decks/{deck_id}/chats/{chat_id}/messages` | Sends a question |
| `POST /decks/{deck_id}/chats/{chat_id}/stop` | Stops the message in progress |
| `DELETE /decks/{deck_id}/chats/{chat_id}` | Deletes a conversation |

- **Sending:** the page gives the question, up to 2,000 characters, and its trial list. The hub adds the scope: the current version, target and settings. It also makes sure there is a current analysis. The page can't choose any of that.
- **Replies:** sending and stopping give back the whole conversation. Empty fields are left out.
- **New error codes:** `409 chat_busy`, `409 chat_off` and `429 chat_limit`, each with a sentence for the page.
- **"Try again"** sends the question as a new message.

**When the chat is off,** the list says so with the reason, and old conversations can still be read. Each of these turns off only the chat: AI settings missing, no `ANALYSIS_URL`, a container without the SDK, or a database without `00018`. The SDK is loaded when the worker starts, not with the app. The worker waits for the tables, so the order of updating does not matter.

## Settings

| Setting | Where | Default |
| --- | --- | --- |
| `ANALYSIS_URL` | `docker-compose.yml` | None. Without it only chat is off |
| `LLM_CHAT_MODEL` | `.env`, optional | `LLM_DEEP_MODEL` (Sol today) |
| Limits: 30 a day, 300 a month, and the table under "The loop" | `config/rules/llm.yaml`, new `chat` section | As listed |

- Neither setting joins the required list, so a missing one can't turn off the other AI features.
- `LLM_REASONING_EFFORT` is used as today. `LLM_MAX_OUTPUT_TOKENS` is not: chat has its own, smaller limit.
- `requirements.txt` gains `pydantic-ai-slim[openai]==2.84.0`, so the container must be rebuilt.
- `loop.py` turns off the SDK's update check and banner.
- Chat needs a provider with the Responses API. The other AI features don't.

**Every question costs money** once the AI settings are filled in.

**Migration and tests.** `scripts/test-db.sh` used to run every new migration on the live database too. It now does that only on a new server that has no roles yet, and reads the migration files directly instead of the copy in the image. `00018`, the chat's migration, only adds: two tables, one column and one allowed value.

## Risks and what covers them

| Risk | Cover |
| --- | --- |
| Text in a card or deck name tries to instruct the AI | Tools only read, the deck is fixed, and the page shows no links, images or HTML |
| Runaway cost | Limits per message, per day and per month. No retries |
| A wrong but confident answer | Lookups, the answer check, and the AI label. Not fully solved |
| An SDK upgrade changes behaviour | Exact version, one file, and tests of every behaviour we rely on |
| A bug in chat breaks other AI features | Separate thread, tables and client |
| Private text in logs | Logs hold message numbers, tool names and times, not questions or answers |

## Tests

All use the SDK's scripted fake AI. `ALLOW_MODEL_REQUESTS = False` blocks real calls in the whole test suite.

| Area | Must show |
| --- | --- |
| Tools | Good, bad and missing input for each. A slow or broken service gives `unavailable` |
| Scope | No deck or version number reaches the AI. No input reaches another deck |
| Loop | Each limit holds and still gives an answer where it should. Stop works between steps |
| Unfinished deck | A made-up deck with open slots gets the right brief and no 100-card failure text |
| Check | A card without its text seen is sent back once, then marked. Planted mistakes are caught. One-word names such as Lembas are found |
| Store | The daily limit holds with two sends at once. A second message on one deck is refused. Deleting a conversation doesn't give messages back |
| Endpoints | Replies fit the contract. A conversation can't be reached through another deck. Each reason for being off leaves the other AI features working |
| Worker | A restart fails the running message and never repeats an AI call |

The 14 trial questions stay as a paid check, run only with Donovan's OK.

**Checked with a fake AI:** sending an answer back once and keeping it if it is still wrong, stopping between steps, taking tools away at a token ceiling, logging tokens per call from a background thread, and replaying history from our own rows. When tools are taken away, the SDK adds a line to the conversation naming them. That is harmless, but `loop.py` should have a test that notices if it changes.

## Decided

| Question | Built |
| --- | --- |
| When an answer still names an unchecked card after one try, show it or hide it? | Show it, marked "Not checked" |
