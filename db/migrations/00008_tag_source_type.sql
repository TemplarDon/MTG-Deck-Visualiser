-- MVP2 rules can tag a card from its type line (e.g. every Instant is a spells enabler).
-- +goose Up
ALTER TABLE analysis.card_mechanics DROP CONSTRAINT IF EXISTS card_mechanics_source_check;
ALTER TABLE analysis.card_mechanics ADD CONSTRAINT card_mechanics_source_check
  CHECK (source IN ('regex', 'oracle_tag', 'type'));

-- +goose Down
SELECT 1;
