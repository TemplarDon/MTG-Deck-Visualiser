-- The AI's explanation of one suggested card or cut in one decklist, written only when the user asks for it.
-- +goose Up
CREATE TABLE llm.suggestion_reasons (
  decklist_hash  text NOT NULL,
  side           text NOT NULL CHECK (side IN ('add', 'cut')),
  oracle_id      text NOT NULL,
  prompt_version text NOT NULL,
  model          text NOT NULL,
  reason         text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (decklist_hash, side, oracle_id, prompt_version)
);
GRANT ALL ON llm.suggestion_reasons TO llm_rw;

ALTER TABLE llm.jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE llm.jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('card_pass', 'review', 'deck_notes', 'keywords', 'suggestion_reason'));
ALTER TABLE llm.usage DROP CONSTRAINT usage_purpose_check;
ALTER TABLE llm.usage ADD CONSTRAINT usage_purpose_check CHECK (purpose IN ('card', 'escalation', 'summary', 'deep', 'notes', 'keywords', 'reason'));

-- +goose Down
-- The wider job and usage checks are left in place: rows may already use them.
DROP TABLE llm.suggestion_reasons;
