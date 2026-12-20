-- A deck from a site is stored once: a second import of the same source deck reuses that deck.
-- Pasted lists have no source deck id, so they are not covered.
-- +goose Up
CREATE UNIQUE INDEX decks_source_unique ON app.decks (source_site, source_deck_id)
  WHERE source_deck_id IS NOT NULL;

-- +goose Down
DROP INDEX app.decks_source_unique;
