-- 00004 gained the preview column and the 'ready' status after the first databases were created.
-- This brings those databases up to date; on a fresh database it changes nothing.
-- +goose Up
ALTER TABLE app.imports ADD COLUMN IF NOT EXISTS preview jsonb;
ALTER TABLE app.imports DROP CONSTRAINT IF EXISTS imports_status_check;
ALTER TABLE app.imports ADD CONSTRAINT imports_status_check
  CHECK (status IN ('fetching', 'needs_input', 'ready', 'done', 'failed'));

-- +goose Down
SELECT 1;
