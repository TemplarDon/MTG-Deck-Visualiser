-- Owned by api.
-- +goose Up
CREATE TABLE app.decks (
  id                   bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  name                 text NOT NULL,
  commander_oracle_ids text[] NOT NULL DEFAULT '{}',
  color_identity       text[] NOT NULL DEFAULT '{}',   -- WUBRG order; empty = colourless
  source_site          text NOT NULL DEFAULT 'archidekt',
  source_url           text,
  source_deck_id       text,
  current_version_id   bigint,
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  opened_at            timestamptz
);

CREATE TABLE app.deck_versions (
  id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  deck_id       bigint NOT NULL REFERENCES app.decks(id) ON DELETE CASCADE,
  decklist_hash text NOT NULL,   -- sha256 hex of sorted "oracle_id:qty" lines, commander + main, joined by "\n"
  note          text,
  created_at    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX deck_versions_deck ON app.deck_versions (deck_id, created_at DESC);
ALTER TABLE app.decks ADD CONSTRAINT decks_current_version_fk
  FOREIGN KEY (current_version_id) REFERENCES app.deck_versions(id) ON DELETE SET NULL;

CREATE TABLE app.deck_cards (
  version_id  bigint NOT NULL REFERENCES app.deck_versions(id) ON DELETE CASCADE,
  oracle_id   text NOT NULL,
  board       text NOT NULL CHECK (board IN ('commander', 'main', 'maybe')),
  qty         integer NOT NULL CHECK (qty > 0),
  name        text NOT NULL,
  scryfall_id text,
  site_tags   text[] NOT NULL DEFAULT '{}',
  PRIMARY KEY (version_id, oracle_id, board)
);

CREATE TABLE app.deck_intent (
  deck_id        bigint PRIMARY KEY REFERENCES app.decks(id) ON DELETE CASCADE,
  target_bracket smallint CHECK (target_bracket BETWEEN 1 AND 5),   -- null = not sure
  win_turn       text CHECK (win_turn IN ('by_4', '5_6', '7_8', '9_plus')),
  is_cedh        boolean,
  combo_timing   text CHECK (combo_timing IN ('early', 'late', 'none')),
  updated_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app.imports (
  id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  url             text NOT NULL,
  status          text NOT NULL CHECK (status IN ('fetching', 'needs_input', 'ready', 'done', 'failed')),
  preview         jsonb,          -- ImportPreview shown before the user confirms
  normalised      jsonb,          -- NormalisedDeck from importer
  resolved        jsonb,          -- carddb /resolve response
  pending_choices jsonb,          -- PendingChoices shown to the user
  error           jsonb,          -- {code, message, service}
  deck_id         bigint REFERENCES app.decks(id) ON DELETE SET NULL,
  created_at      timestamptz NOT NULL DEFAULT now(),
  updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE app.settings (
  key   text PRIMARY KEY,
  value jsonb NOT NULL
);
INSERT INTO app.settings (key, value) VALUES ('extra_turn_threshold', '2');

-- +goose Down
DROP TABLE IF EXISTS app.settings, app.imports, app.deck_intent, app.deck_cards;
ALTER TABLE IF EXISTS app.decks DROP CONSTRAINT IF EXISTS decks_current_version_fk;
DROP TABLE IF EXISTS app.deck_versions, app.decks;
