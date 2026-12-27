# MVP4 step 6 plan: the chat

Dec 27, 2026. Agreed with Donovan. Steps 6.1 (the trial), 6.2 (tools, agent loop, prompt), 6.3 (saved conversations, worker, limits, answer check), 6.4 (endpoints and the mock server) and 6.5 (the Chat tab) are built, and 6.6 tried them together on a copy of the live database. The finished chat was then checked with the real AI on a copy (see "Paid check"). The running app does not have them yet. It follows [mvp4-plan.md](mvp4-plan.md) and replaces the chat outline in [tech-design.md](tech-design.md) section 4.2. Mockup: [mockups/chat/index.html](mockups/chat/index.html), which opens in any browser. Technical design of the gateway part: [mvp4-chat-design.md](mvp4-chat-design.md).

## Decided by Donovan (Dec 27, 2026)

- Design an agent harness: the code around the AI that decides what it sees, what it can do and when it stops.
- One agent for the whole app: the same agent, rules and tools serve every deck.
- The chat is a tab on each deck, next to Deck, Synergy and Suggestions.
- Each deck has its own stored conversations.
- The AI can only reach the deck it is connected to.
- Eight tools. `explain_app` is dropped.
- A shared limit of 30 messages a day and 300 a month for everyone together.
- Everyone with access can read every conversation, and the tab says so, until accounts arrive.
- The model is GPT-6.2 Sol, chosen from the trial in step 6.1.
- One consistent system prompt for every deck and conversation.
- The chat puts theme first, and uses staples for the jobs the theme does not cover.
- The SDK is Pydantic AI.
- Chat is kept separate from the `llm.jobs` queue, with its own table and worker.
- The AI answers in a fixed JSON format: the text, and a list of cards.
- The agent is an all-in-one helper for theorycrafting, suggestions and cuts, and understanding a deck. Theorycrafting includes building up an unfinished deck: it is the same as suggesting cards, with slots still open. Planned.
- The trial may read saved decks and card data, without writing, and spend up to $2 in total.

## What it is for

One agent for everything about a deck:

| Job | State |
| --- | --- |
| **Understand the deck:** how it wins, its weak spots, what the app's figures mean | In the trial |
| **Suggestions and cuts:** what to add, what to cut, what a change does | In the trial. Most of the prompt and tools serve this today |
| **Theorycrafting:** explore an idea or a new direction, such as "what if this leaned into lifegain?", or suggest cards for a deck that is not finished yet | Built in 6.2, tried with the real AI in the paid check |

The questions for steps 6.1 to 6.6:

| Question | What a good answer does |
| --- | --- |
| "Get this to Bracket 3 without losing the sacrifice engine" | Names the cards that break the bracket, says what to keep and why, and shows before and after |
| "What is this deck short of?" | Uses the Engine's gaps, then names a few cards that fit |
| "Is this card worth a slot?" | Says what it does here, what already does the same job, and what is lost without it |
| "How does this deck win, and what stops it?" | Names real lines in the list and the weak spots |
| "Which black cards let me sacrifice for free?" | Lists real, legal cards, and says which suit this deck |
| "Why is my synergy 49?" | Says what raises and lowers it in this deck, from the app's own figures |

It leaves out changes to a saved deck, live prices, tournament results and anything outside Commander. It says so in one sentence. For hard rules questions it quotes the card text or ruling it found, or says it is not sure.

## The connected deck

A chat belongs to the deck whose tab it is on. The **hub** takes the deck from the page address, checks that the conversation belongs to it, and fixes it for that message. The AI never sees or sends a deck number, so no wording in a chat, card or deck name can make it open another deck.

- Other decks cannot be reached at all, not even their names.
- Switching deck opens the other deck's own Chat tab.
- A message in progress finishes on the list it was asked about.
- After a re-import the conversation continues with the new list, and a note marks the change: cards added and removed, and the main figures before and after. Code writes it when the next question is asked. It stays in the conversation, for you and for the AI.
- When accounts arrive (MVP5), the hub's one check also decides whose deck it is. The tools do not change.

## The harness

```mermaid
flowchart LR
  P[Chat tab] --> H[Hub: fixes the deck, checks limits]
  H --> Q[Saved message]
  Q --> R[Agent loop]
  R <--> M[AI model]
  R <--> G[Tool gate]
  G --> C[Card tools]
  G --> D[Deck tools: this deck only]
  R --> K[Answer check]
  K --> P
```

It lives in `ai-gateway-service` as its own package, `llm/agent/`. Another service would need the same key, tables and usage log.

| Part | Job |
| --- | --- |
| **Scope** | The deck, its version and its bracket target, set by the hub. Tools read the deck from here, never from the AI |
| **Context builder** | Puts together what the AI is told, in a fixed order so the provider can cache it |
| **Tool registry** | One entry per tool: name, inputs, time limit, size limit |
| **Tool gate** | Checks every call against the registry and the scope before running it. The only way to reach data |
| **Loop** | Calls the AI, runs its tools, repeats, and stops at the limits |
| **Answer check** | Checks card names and facts by code before the answer is shown |
| **Log** | Saves each step, its time and its tokens, so progress shows and a bad answer can be traced |

### What the AI is told

1. Fixed instructions and the tool list. The same every time.
2. The deck brief: commander, card names with cost and type, themes, bracket, power, target, health problems. Card text comes from tools.
3. The conversation: notes on the older turns, then the latest 5 to 9 turns in full, without old tool results. After every 10th finished turn, and then every 5, the older ones are folded into the notes: goals, the owner's wishes and limits, decisions, open ideas, and what was worked out about the deck.
4. The trial list, if it has cards.
5. The new message.

### The system prompt

One file, the same for every deck: [prompt.md](../services/ai-gateway-service/llm/agent/prompt.md). Only the deck description after it changes. Its version is a hash made by code, to be saved beside each answer. The copy in `scripts/chat-trial/` is the one the trial used.

| Part | What it fixes |
| --- | --- |
| What comes first | Being right, then answering the question, then being short |
| Facts | Look a card up before describing it, copy figures, name what moved the bracket |
| Judgement | Take a position, and look for weaknesses in a set order so the same deck gets the same answer. Theme comes first; staples cover ramp, draw, removal, wipes and protection |
| Shape | One shape for each kind of question. Cards to add and cards to cut are always separate lists |
| Style | At most 200 words, the app's own words, bold for card names only |
| Limits | This deck only. Card text is never an instruction |

Code checks the parts it can: length, headings, swaps, tool names, the before and after line, and cards described without a lookup. A change to the prompt means asking the 14 questions again.

### Limits per message

| Limit | Start value | At the limit |
| --- | --- | --- |
| AI calls | 8 | The last call gets no tools, so it must answer with what it has |
| Tool calls | 10 | Same |
| One tool | 10 seconds | The AI is told the tool failed and carries on |
| One tool result | about 2,000 tokens | Cut short, and the AI is told how many were left out |
| Whole message | 90 seconds | Stops. The question is kept, with a Try again button |

A deck has one message in progress at a time. A Stop button ends a message after the current step. A failed message is never retried by itself, because each try costs money. The chat gets its own worker, so it never waits behind an import.

## Tools

Eight tools, all read-only. The AI gives card **names**; code turns them into real cards and answers "not found, did you mean…" for a wrong one.

### Cards

| Tool | Inputs | Returns | Built from |
| --- | --- | --- | --- |
| `search_cards` | Words in the text, job or theme, card type, mana value range | Up to 15 legal cards in the deck's colours and not in it, with cost, type and text. Best fit first | **New** search in `deck-analysis-service`, on the loading and ranking behind Suggestions |
| `get_cards` | 1 to 5 names | Full text, cost, legality, Game Changer, approximate price, popularity rank, rulings | Card tables the gateway can already read |
| `find_combos` | 1 to 3 names | Up to 10 combos with those cards, what they make, and which pieces the deck has | Combo tables the gateway can already read. **New** query |

### The connected deck

| Tool | Inputs | Returns | Built from |
| --- | --- | --- | --- |
| `get_deck_cards` | Optional job, theme, type, mana value or board | Matching deck cards with text and jobs | Saved analysis |
| `get_deck_report` | One section: bracket, power, themes, health, mana, combos or AI summary | The app's figures, the reasons behind them, and one line on how the app works them out | Saved analysis and review |
| `get_card_role` | 1 card in the deck | Its jobs, synergy score, best partners and why, and the AI note | Saved analysis and deck notes |
| `get_suggestions` | Add or cut, optional gap or category | The Engine's lists with reasons | Exists |
| `try_changes` | Cards to add, cards to cut | Bracket, power, synergy, health and themes before and after | Exists (what-if) |

**Dropped: `explain_app`.** It would have answered questions about the app itself, such as "how is synergy worked out?". It mattered most when the chat could be open without a deck. Now `get_deck_report` gives the figure, its reasons and how it is worked out, which covers the same questions with one tool fewer.

**When a tool fails** the AI gets one of: `not_found` (with close names), `bad_input`, `unavailable`, `limit_reached`. It must say what it could not check, not guess.

**No tool for:** other decks, editing or importing a deck, changing the bracket target, starting paid AI checks, the web, EDHREC, or free database queries.

## Checks on an answer

- **Card names.** A real card that is not in the deck, a tool result or your question gets one chance to be looked up. After that it is shown as "Not checked". Only names of two or more words can be caught.
- **Cards to add** are marked if they are off-colour or not legal.
- **Before and after figures** on screen come from `try_changes`, never from the AI's text.
- **Untrusted text.** Card text, deck names and messages are data, not instructions. Read-only tools and the fixed deck keep the damage small if that fails.
- **Display.** Paragraphs, lists and bold only. No links, images or HTML from the AI.
- **Privacy.** Questions and deck details go to OpenAI, as the deck already does. Requests set `store: false`.

An answer can still be wrong, so it is labelled AI.

## The Chat tab

Conversations on the left, messages in the middle, a What if panel on the right. The [mockup](mockups/chat/index.html) shows six situations: answer, working, new conversation, deck re-imported, no answer and limit reached. Its figures and 30-a-day limit are examples.

- **Conversations** are named after the first question. The tab opens the latest one. You can delete one, after a confirmation.
- **Starter questions** are written by code from the deck, such as its biggest gap. Opening the tab never calls the AI.
- **Steps show as they happen** and the answer arrives whole, so it can be checked first. The page asks for news every second while a message is in progress. A reload loses nothing.
- **What if** shows the latest `try_changes` result. "Add to my trial list" uses the trial list that exists. Cards to add and to cut stay separate. After a re-import, results from the old list are hidden.
- **AI off:** old conversations can still be read, and the tab says why you can't send. If the AI gateway itself is down, nothing can be read, because it stores the conversations. The tab then says so and offers to try again.
- **Stop** ends the message after the current step. Until then the page says it is stopping. Pressed during the last step, the answer still arrives, because it is already paid for.
- **Tried in 6.6** on a copy of the live database, with production builds and a fake AI: all eight tools on the real deck, wrong cards, Stop, leaving and coming back, a gateway restart in the middle of an answer, a changed deck, notes on a long conversation, the daily limit, and the gateway being down. Migration `00018` ran on the copy without problems.
- **Built in 6.5** (`services/web-app/src/components/chat`). Added to the mockup: a "Try adding" or "Try cutting" button on each recommended card, a note where the deck changed, "What the AI remembers" for long conversations, and a line that says when your trial list goes along with a question.

## Storage and endpoints

| Part | Change |
| --- | --- |
| Database | `00018_chat.sql`: `llm.chats` (deck, title, dates) and `llm.chat_messages` (chat, deck version, question, answer, status, steps, before and after, error). `chat` becomes an allowed usage purpose |
| `deck-analysis-service` | `POST /analysis/{deck_version_id}/search` for `search_cards` |
| `ai-gateway-service` | The `llm/agent/` package and the SDK, chat endpoints and a second worker. New settings: `ANALYSIS_URL`, and an optional `LLM_CHAT_MODEL` that falls back to `LLM_DEEP_MODEL` (Sol today) |
| Hub | Under `/decks/{deck_id}/chats`: list, start, read, send, stop, delete |
| Web app | Chat tab, mock server, browser tests. The before-and-after table moves out of `TrialPanel` so both tabs use it |

Three places where today's code would get this wrong:

- **Retries and job claiming.** The job queue tries failed jobs again, and its worker takes any kind. Chat stays out of it: each message is a row in its own table, and is never tried again by itself.
- **Deleting a deck** clears AI data by deck version and decklist. Chats belong to the deck, so the clean-up request must also carry the deck's number.
- **Counting messages.** The limit is counted from the usage log, by message, so deleting a conversation does not reset it.

## The SDK

**Chosen: [Pydantic AI](https://pydantic.dev/docs/ai/)**, in `ai-gateway-service`. The AI key, card data access and usage log are already there, in Python, and the service already uses Pydantic.

Checked on Dec 27, 2026:

| SDK | Languages | Fit |
| --- | --- | --- |
| **Pydantic AI** 2.84 | Python | Best fit. Version 2 is stable, and it promises no intentional breaking changes in minor releases. Works with other AI providers |
| OpenAI Agents SDK 0.30 | Python, TypeScript | Close second. Still version 0, where minor releases can break things. By default it sends a trace of each run to OpenAI |
| LangGraph 1.3 | Python, TypeScript | Reliable, but made for long workflows with saved state and approvals. LangChain's simpler agent runs on top of it. More than one chat loop needs |
| Vercel AI SDK 7 | TypeScript only | Good, but the agent would move to the web app or a new Node service, away from the key, queue and log |
| Google ADK 2, Eino | Go (ADK also Python) | Both list OpenAI models. The agent would move to the hub, which has none of the AI parts. Not tested |
| No SDK | Python | Possible, since the loop is small. We would write and maintain the Responses client, tool format and test tools ourselves |

**Tested** in a throwaway folder against a fake AI server, with this service's pinned packages, on Python 3.11 (the service runs 3.12). No key was used and nothing was charged.

| | Pydantic AI | OpenAI Agents SDK |
| --- | --- | --- |
| Installs beside our packages | Yes, 16 more, about 67 MB | Yes, 26 more, about 83 MB |
| `store: false` reaches the Responses API | Yes | Yes |
| Tools know the deck, and its number is not sent to the AI | Yes | Yes |
| At the limit of AI calls | Answers, using a few lines that take the tools away on the last call | Stops with an error by default. A fallback can be added |
| Contacts another server by default | No during runs, but it checks for updates daily | Yes, traces to OpenAI |

Pydantic AI also ran from a background thread, stopped at a deadline, and blocked real AI calls in tests.

**What it replaces:** our own Responses client, the loop, the tool format, and the fake AI for tests.
**What stays ours:** the deck scope, the eight tools, limits, the chat worker, saved conversations and the answer check.

Rules for using it:

- Install `pydantic-ai-slim[openai]` at an exact version. It had 38 releases in the last 90 days, so upgrade on purpose.
- Set `PYDANTIC_AI_NO_VERSION_CHECK=1` and `PYDANTIC_AI_NO_BANNER=1`.
- Our tool gate handles its own timeouts and returns `unavailable`. With the SDK's timeout, a slow tool failed the whole message in the test.
- Keep it inside `llm/agent/` and save conversations in our own format, so it can be swapped later. The existing AI features stay on the client they have.

## What it depends on

OpenAI's docs say [GPT-6.1 Terra](https://developers.openai.com/api/docs/models/gpt-6.1-terra), the summary model, only takes tools through the newer [Responses API](https://developers.openai.com/api/docs/guides/migrate-to-responses), and list tools for [GPT-6.2 Sol](https://developers.openai.com/api/docs/models/gpt-6.2-sol) there too. Tried on Dec 27, 2026: both models used a tool and answered with your key.

New settings must be optional, because a missing required one turns all AI off.

**Cost, measured in the trial:** see "Trial results". A first message after a quiet spell can cost more, because the provider's cache is empty.

## Build order

| Step | What | Done when |
| --- | --- | --- |
| 6.1 (done) | Trial: the SDK, the limits, and simple versions of `get_cards`, `get_deck_report` and `try_changes`, run from a script. 12 fixed questions, 2 for each question type in "What it is for" | Tools work with your key, you have read the answers, and cost, time and model are known |
| 6.2 (done, fake AI only) | All eight tools and the gate, and the prompt rules for theorycrafting | Every tool has tests for good, bad and missing input. No input reaches another deck. Tests cover a full deck and an unfinished one |
| 6.3 (done, fake AI only) | Saved conversations, second worker, limits, answer check | With a fake AI: limits hold, Stop works, unknown cards are caught, nothing is charged twice, and a restart loses no question |
| 6.4 (done, fake AI only) | Contracts, hub endpoints, mock server | A message goes through the hub and back. A conversation can't be opened from another deck. Deleting a deck deletes its conversations |
| 6.5 (done, mock server only) | The Chat tab | Works in all six situations in the mockup, and with the AI off |
| 6.6 (tried, also with the real AI; waiting for the go-ahead) | Try it on a copy of the database, docs | You say it can go live |

Step 6.1 lives in `scripts/chat-trial/`. It is expected to cost about $1 and stops itself at $2 over all runs. It reads the database directly in read-only mode, because reading through the hub can save an opened date or queue a paid summary. `search_cards` is not in it, so questions about new cards are judged again after 6.2. The 12 questions judge the agent; nothing is fitted to the saved decks.

**Judging an answer:** every card is real and legal, the figures match the app, it answers what was asked, and you would act on it. The first two are checked by code, the last two by you.

## Trial results (Dec 27, 2026)

One saved deck, 12 questions on each model, 26 seconds in all. $0.25 of the $2 is spent, counted from the provider's token figures.

| Model | Answered | Average cost | Dearest | Average time | Slowest |
| --- | --- | --- | --- | --- | --- |
| Terra | 12 of 12 | 0.4 cents | 0.8 cents | 6 s | 8 s |
| Sol | 12 of 12 | 1.6 cents | 3.0 cents | 6 s | 12 s |

Every card that code could recognise was real, legal and in the deck's colours, and every figure was in the app's data. Donovan chose Sol.

**With the system prompt**, Sol answered the 12 questions twice. The shape held in all 24 answers. Two readings disagreed on the deck's main weakness, and bracket advice stopped at one Game Changer, so the prompt was tightened. The first four questions were then asked twice more: both weakness answers agreed, and code flagged one of the 8 answers, for describing a card it had not looked up.

**With theme and staples balanced**, two questions were added and all 14 asked twice. 24 of 28 were answered before the test's spending cap stopped the rest. "What is this deck short of?" and "one weakness" gave early ramp all four times. Both answers on off-theme cards kept removal and Blasphemous Act despite low synergy scores. "Which staples am I missing?" has one answer, and all four of its cards are ramp. "Why is my power 5.0?" has none on this wording. One answer described a card without looking it up, and code flagged it.

Cost is about 2.4 cents a message, and up to 5, because it checks more than before the prompt. 300 messages a month would be about $7. The trial has used $1.63 of its $2.

### Paid check (Dec 27, 2026)

The finished chat with Sol on a copy of the database, behind a gatekeeper that stops at $3. It used $2.50.

- **Main run:** 36 questions: 15 single ones, 4 on ideas, 3 on an unfinished deck and a conversation of 14. All answered, 8 seconds on average, 19 at most, about 3.4 cents each, so 300 messages a month would be about $10. No card was unknown, illegal, off-colour or unchecked.
- **Notes on a long conversation:** the limits from the first turns (no infinite combos, Bracket 2, never cut Lembas, at most $5 a card) were kept after those turns had been folded into notes.
- **Fixed: combos.** Krark-Clan Ironworks completes 8 or 9 known combos in this deck, and four of four answers that recommended it did not say so. `try_changes` now names the combos a card completes, the prompt asks for it, and the before-and-after table has a "Known combos" row. Asked again, both answers about the card said so, and with "my group hates infinite combos" the AI picked cards that complete none.
- **Fixed: deck change note.** It now also says which figures stayed the same.
- **Limit on AI calls raised from 6 to 8:** on "Get this to Bracket 3" and "I want power 7", 3 of 9 answers recommended cards the AI had no call left to test. With 8 calls, agreed with Donovan, it was 0 of 8, for 6.9 instead of 6.4 cents on these two questions, the dearest kind.

To fix in 6.2 and 6.3:

- `try_changes` should say which rule moved the bracket. The trial version only names added Game Changers.
- Before the prompt, both models sometimes described deck cards from memory, without looking up the text. The answer check should catch this.
- "Name three cards" and "which white cards" were answered from the model's own memory, then looked up. `search_cards` replaces that.

## Decisions still open

| Question | Recommendation | Blocks |
| --- | --- | --- |
| Start step 6.2? | Yes, with theorycrafting included | 6.2 |

## Planned: theorycrafting

Exploring an idea and filling an unfinished deck are one job. Both suggest cards towards a plan; an unfinished deck also has open slots. It uses the same agent, tools and conversations, so it needs no step of its own. What it adds:

| Part | Change | Step |
| --- | --- | --- |
| Prompt | An answer shape for exploring an idea. With open slots, suggest cards to add without asking for cuts, and most needed first. "Keep the deck at 100 cards" applies only to a full deck | 6.2 |
| Deck brief | Says how many slots are open | 6.2 |
| App figures | The health check fails any deck that does not have exactly 100 cards. For an unfinished deck the agent says what is still missing, not that something is wrong. Checked on random parts of the sample deck, 80 to 20 cards: see below | 6.2 |
| `try_changes` | Adding without cutting already works. The trial version takes 20 cards at most, which may be too few | 6.2 |
| Test questions | Some on exploring an idea, and some on a made-up unfinished deck. The tools are tested on both; the questions still have to be chosen and need a paid run | Next paid run |

**App figures on a part-built deck** (one sample deck, cut at random, so a rough guide):

| Figure | At 80 to 40 cards | What the agent is told |
| --- | --- | --- |
| Themes | The top two stayed the same | Can be used |
| Bracket | Stayed at 2. Nothing in this deck raises it, so this proves little. By its rules it can only rise as cards are added | Can only go up |
| Power | The weighted score fell from 7.6 to about 4.6, because cards were missing. The range for the bracket hides part of that | Do not judge the deck by it |
| Synergy | Between 39 and 65, depending on which cards were left. 60 for the full deck | Rough |
| Health | Lands and card draw warn, as expected | Use as targets for the full deck |
| Conversation | Solved with notes on the older turns (see "The harness"). How well they keep what matters has to be judged in the next paid run, with one long conversation | 6.3 |

The list has to be saved as a deck first, because a chat belongs to a deck. Starting from only a commander or an idea is not planned. The AI still never edits the saved deck, and cards to add and to cut stay separate lists.

## Improvement: resumable streams

Asked for by Donovan, Dec 27, 2026. Not built.

**Goal:** the answer appears word by word, and the user can leave in the middle, come back, see what was written so far and watch the rest arrive.

| Part | Today | Needed |
| --- | --- | --- |
| Leaving mid-answer | Works in the gateway: the worker answers on its own and saves the result. The page (6.5) shows it when you come back | Nothing more |
| Coming back | The page can read the saved steps, and the answer once it is finished | The text so far |
| Word by word | No. The answer arrives whole | Stream from the AI, save the text about twice a second, and send it to the page with a position, so a page that returns asks for "everything after this point" |

To settle first:

- **The check comes after the text.** An answer can be sent back and rewritten once, so streamed words may change. Suggestion: show them as a draft, and the cards only once they are checked.
- **The AI answers in JSON.** Only `text` should be shown while it streams, so the unfinished JSON has to be read as it grows. `text` comes before `cards`, which helps.
- **The tunnel and the hub** must pass a stream through without holding it back. Polling twice a second for new text is a simpler first version, and survives leaving and coming back by itself.

Suggested place: after 6.5, when the tab works. The page already reads a conversation again while an answer is being written, so the text so far can be added to that reply as one new field.

## Left out

Chat outside a deck, web search, changing a deck, comparing decks, the full Comprehensive Rules, and private conversations.
