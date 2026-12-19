-- The AI's note on what each card does in one decklist (keyed like reviews, so identical lists share it).
-- basis = hash of what the note was written from, so it is rewritten when that changes.
-- +goose Up
CREATE TABLE llm.deck_notes (
  decklist_hash  text NOT NULL,
  oracle_id      text NOT NULL,
  prompt_version text NOT NULL,
  basis          text NOT NULL,
  model          text NOT NULL,
  note           text NOT NULL,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (decklist_hash, oracle_id, prompt_version)
);
GRANT ALL ON llm.deck_notes TO llm_rw;

ALTER TABLE llm.jobs DROP CONSTRAINT jobs_kind_check;
ALTER TABLE llm.jobs ADD CONSTRAINT jobs_kind_check CHECK (kind IN ('card_pass', 'review', 'deck_notes'));
ALTER TABLE llm.usage DROP CONSTRAINT usage_purpose_check;
ALTER TABLE llm.usage ADD CONSTRAINT usage_purpose_check CHECK (purpose IN ('card', 'escalation', 'summary', 'deep', 'notes'));

-- +goose Down
-- The wider job and usage checks are left in place: rows may already use them.
DROP TABLE llm.deck_notes;
