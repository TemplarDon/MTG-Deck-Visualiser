-- AI-made keywords. tag_proposals keeps every proposal and what happened to it; ai_keywords is the overlay
-- analysis reads. Set enabled = false to switch a bad one off.
-- +goose Up
CREATE TABLE llm.tag_proposals (
  id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  decklist_hash  text NOT NULL,
  prompt_version text NOT NULL,
  model          text NOT NULL,
  name           text NOT NULL,
  proposal       jsonb NOT NULL,
  outcome        text NOT NULL,             -- 'accepted', 'merged:<keyword id>' or 'rejected: <reason>'
  created_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX tag_proposals_deck ON llm.tag_proposals (decklist_hash, prompt_version);

CREATE TABLE llm.ai_keywords (
  id                  text PRIMARY KEY,     -- 'ai_' + slug of the name
  name                text NOT NULL,
  definition          text NOT NULL,
  enabler_description text NOT NULL,
  payoff_description  text NOT NULL,
  enabler_patterns    text[] NOT NULL DEFAULT '{}',   -- regex over lower-cased oracle text
  payoff_patterns     text[] NOT NULL DEFAULT '{}',
  cards               jsonb NOT NULL DEFAULT '[]',    -- [{oracle_id, role}] the AI named
  relations           jsonb NOT NULL DEFAULT '[]',    -- [{keyword, weight 1-3}] to other keywords
  model               text NOT NULL,
  source_decklist     text NOT NULL,
  enabled             boolean NOT NULL DEFAULT true,
  created_at          timestamptz NOT NULL DEFAULT now()
);
GRANT ALL ON llm.tag_proposals, llm.ai_keywords TO llm_rw;
GRANT SELECT ON llm.ai_keywords TO analysis_rw;

ALTER TABLE llm.jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE llm.jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('card_pass', 'review', 'deck_notes', 'keywords'));
ALTER TABLE llm.usage DROP CONSTRAINT usage_purpose_check;
ALTER TABLE llm.usage ADD CONSTRAINT usage_purpose_check CHECK (purpose IN ('card', 'escalation', 'summary', 'deep', 'notes', 'keywords'));

-- +goose Down
DROP TABLE llm.ai_keywords;
DROP TABLE llm.tag_proposals;
