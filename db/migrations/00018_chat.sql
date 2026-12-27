-- Deck chat: conversations, and one row for each question with its answer. A message row is also its own queue entry.
-- +goose Up
CREATE TABLE llm.chats (
  id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  deck_id    bigint NOT NULL,
  title      text NOT NULL,                      -- from the first question
  deck_state jsonb,                              -- the list and main figures when it was last asked about, to notice changes
  memory     jsonb,                              -- the AI's notes on the older turns
  memory_through bigint NOT NULL DEFAULT 0,      -- the last message those notes cover
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX chats_deck ON llm.chats (deck_id, updated_at DESC);

CREATE TABLE llm.chat_messages (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  chat_id         bigint NOT NULL REFERENCES llm.chats(id) ON DELETE CASCADE,
  deck_id         bigint NOT NULL,
  deck_version_id bigint NOT NULL,
  scope           jsonb NOT NULL,                -- what the question was asked about, fixed when it is sent
  question        text NOT NULL,
  deck_change     jsonb,                         -- how the deck changed since the question before; shown above this one
  status          text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed', 'stopped')),
  stop_requested  boolean NOT NULL DEFAULT false,
  steps           jsonb NOT NULL DEFAULT '[]',   -- tool, inputs, outcome, seconds
  answer          text,
  cards           jsonb NOT NULL DEFAULT '[]',   -- the AI's name, role and reason, with card data added by code
  notes           jsonb NOT NULL DEFAULT '[]',   -- what the checks found, for us and not for the page
  changes         jsonb,                         -- the last try_changes: added, cut, before, after
  error           text,                          -- a plain sentence for the page
  model           text,
  prompt_version  text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX chat_messages_chat ON llm.chat_messages (chat_id, id);
-- One question in progress per deck, also when two people send at the same moment.
CREATE UNIQUE INDEX chat_one_at_a_time ON llm.chat_messages (deck_id) WHERE status IN ('queued', 'running');
GRANT ALL ON llm.chats, llm.chat_messages TO llm_rw;

-- No foreign key: the token log outlives a deleted conversation, so deleting one gives no messages back.
ALTER TABLE llm.usage ADD COLUMN chat_message_id bigint;
ALTER TABLE llm.usage DROP CONSTRAINT usage_purpose_check;
ALTER TABLE llm.usage ADD CONSTRAINT usage_purpose_check CHECK (purpose IN ('card', 'escalation', 'summary', 'deep', 'notes', 'keywords', 'reason', 'chat'));

-- +goose Down
-- The wider usage check is left in place: rows may already use it.
DROP TABLE llm.chat_messages, llm.chats;
ALTER TABLE llm.usage DROP COLUMN chat_message_id;
