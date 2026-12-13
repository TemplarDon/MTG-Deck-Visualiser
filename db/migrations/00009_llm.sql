-- MVP2: AI deck understanding. Owned by the llm service; analysis reads card_llm_tags.
-- +goose Up
-- +goose ENVSUB ON
CREATE ROLE llm_rw LOGIN PASSWORD '${LLM_DB_PASSWORD}';
-- +goose ENVSUB OFF
CREATE SCHEMA llm;

-- One AI check per card per prompt version. oracle_text_hash = lower-case hex sha256 of card.cards.oracle_text
-- ('' when null), so an errata makes the stored result stale.
CREATE TABLE llm.card_llm_tags (
  oracle_id        text NOT NULL,
  prompt_version   text NOT NULL,
  oracle_text_hash text NOT NULL,
  model            text NOT NULL,
  confidence       text NOT NULL CHECK (confidence IN ('high', 'low')),
  result           jsonb NOT NULL,          -- CardAITags (contracts/common.yaml)
  created_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (oracle_id, prompt_version)
);

CREATE TABLE llm.jobs (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  kind            text NOT NULL CHECK (kind IN ('card_pass', 'review')),
  deck_version_id bigint NOT NULL,
  payload         jsonb NOT NULL,           -- the request body that queued it
  status          text NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed', 'over_budget')),
  attempts        integer NOT NULL DEFAULT 0,
  error           text,
  created_at      timestamptz NOT NULL DEFAULT now(),
  started_at      timestamptz,
  finished_at     timestamptz
);
CREATE INDEX jobs_status ON llm.jobs (status, created_at);
CREATE INDEX jobs_version ON llm.jobs (deck_version_id, kind, created_at DESC);

CREATE TABLE llm.deck_reviews (
  decklist_hash  text NOT NULL,
  level          text NOT NULL CHECK (level IN ('summary', 'deep')),
  prompt_version text NOT NULL,
  model          text NOT NULL,
  sections       jsonb NOT NULL,            -- [ReviewSection]
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (decklist_hash, level, prompt_version)
);

CREATE TABLE llm.usage (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  job_id        bigint,
  purpose       text NOT NULL CHECK (purpose IN ('card', 'escalation', 'summary', 'deep')),
  model         text NOT NULL,
  input_tokens  integer NOT NULL DEFAULT 0,
  cached_tokens integer NOT NULL DEFAULT 0,
  output_tokens integer NOT NULL DEFAULT 0,
  cost_usd      numeric(12, 6) NOT NULL DEFAULT 0,
  at            timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX usage_at ON llm.usage (at);

GRANT USAGE ON SCHEMA llm TO llm_rw;
GRANT ALL ON ALL TABLES IN SCHEMA llm TO llm_rw;
GRANT USAGE ON SCHEMA card TO llm_rw;
GRANT SELECT ON ALL TABLES IN SCHEMA card TO llm_rw;
GRANT USAGE ON SCHEMA llm TO analysis_rw;
GRANT SELECT ON llm.card_llm_tags TO analysis_rw;
-- The card pass sends each card's baseline tags, which analysis owns.
GRANT USAGE ON SCHEMA analysis TO llm_rw;
GRANT SELECT ON analysis.card_mechanics TO llm_rw;

-- +goose Down
DROP SCHEMA IF EXISTS llm CASCADE;
DROP ROLE IF EXISTS llm_rw;
