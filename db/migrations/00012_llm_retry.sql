-- A failed AI job waits before it is tried again.
-- +goose Up
ALTER TABLE llm.jobs ADD COLUMN run_after timestamptz NOT NULL DEFAULT now();

-- +goose Down
ALTER TABLE llm.jobs DROP COLUMN run_after;
