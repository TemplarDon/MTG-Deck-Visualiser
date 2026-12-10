-- Donovan decided on 2026-12-10: no spending cap and no prices. llm.usage keeps token counts only.
-- +goose Up
ALTER TABLE llm.usage DROP COLUMN IF EXISTS cost_usd;
ALTER TABLE llm.jobs DROP CONSTRAINT IF EXISTS jobs_status_check;
ALTER TABLE llm.jobs ADD CONSTRAINT jobs_status_check CHECK (status IN ('queued', 'running', 'done', 'failed'));

-- +goose Down
ALTER TABLE llm.usage ADD COLUMN IF NOT EXISTS cost_usd numeric(12, 6) NOT NULL DEFAULT 0;
