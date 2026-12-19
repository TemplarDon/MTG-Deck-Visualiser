-- A stored analysis records what it depends on, so an out-of-date one is analysed again.
-- +goose Up
ALTER TABLE analysis.deck_analysis
  ADD COLUMN analysis_version text NOT NULL DEFAULT '',   -- rules files, card prompt and code
  ADD COLUMN inputs jsonb NOT NULL DEFAULT '{}';          -- settings used, cards the AI had not answered

-- +goose Down
ALTER TABLE analysis.deck_analysis DROP COLUMN analysis_version, DROP COLUMN inputs;
