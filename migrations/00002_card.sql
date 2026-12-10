-- Card data. Written only by ingest; read by carddb and analysis.
-- All ids are Scryfall UUIDs stored as text.
-- +goose Up
CREATE TABLE card.cards (
  oracle_id       text PRIMARY KEY,
  name            text NOT NULL,             -- full name, "A // B" for multi-face
  layout          text,
  mana_cost       text,
  cmc             double precision,
  type_line       text,
  oracle_text     text,                      -- faces joined with "\n//\n" when the card has no top-level text
  colors          text[] NOT NULL DEFAULT '{}',
  color_identity  text[] NOT NULL DEFAULT '{}',
  keywords        text[] NOT NULL DEFAULT '{}',
  legalities      jsonb  NOT NULL DEFAULT '{}',
  legal_commander boolean NOT NULL DEFAULT false,
  game_changer    boolean NOT NULL DEFAULT false,
  edhrec_rank     integer,
  faces           jsonb,                     -- card_faces array, or null
  image_uris      jsonb,                     -- {small, normal, large, png, art_crop}
  raw             jsonb NOT NULL
);
CREATE INDEX cards_name ON card.cards (lower(name));

CREATE TABLE card.printings (
  scryfall_id      text PRIMARY KEY,
  oracle_id        text,
  name             text,
  set_code         text,                     -- lower case
  collector_number text,
  lang             text,
  rarity           text,
  released_at      date,
  image_uris       jsonb                     -- {small, normal, large, png}
);
CREATE INDEX printings_set_num ON card.printings (set_code, collector_number);
CREATE INDEX printings_oracle ON card.printings (oracle_id);

CREATE TABLE card.card_names (
  name      text NOT NULL,                   -- lower case
  oracle_id text NOT NULL,
  is_exact  boolean NOT NULL,                -- true = full card name, false = a face name
  PRIMARY KEY (name, oracle_id)
);
CREATE INDEX card_names_trgm ON card.card_names USING gin (name gin_trgm_ops);

CREATE TABLE card.oracle_tags (
  id          text PRIMARY KEY,
  slug        text,
  label       text,
  type        text,
  description text
);
CREATE INDEX oracle_tags_slug ON card.oracle_tags (slug);

CREATE TABLE card.card_oracle_tags (
  oracle_id text NOT NULL,
  tag_id    text NOT NULL,
  weight    text,
  PRIMARY KEY (oracle_id, tag_id)
);
CREATE INDEX card_oracle_tags_tag ON card.card_oracle_tags (tag_id);

CREATE TABLE card.rulings (
  oracle_id    text NOT NULL,
  published_at date,
  source       text,
  comment      text
);
CREATE INDEX rulings_oracle ON card.rulings (oracle_id);

-- Commander Spellbook variants with status OK.
CREATE TABLE card.combos (
  id          text PRIMARY KEY,              -- Spellbook variant id
  bracket_tag text,                          -- Spellbook bracketTag, stored raw
  card_count  integer NOT NULL,              -- number of entries in "uses"
  mana_needed text,
  produces    text[] NOT NULL DEFAULT '{}',  -- produces[].feature.name, e.g. "Infinite mana"
  description text,
  popularity  integer
);
CREATE TABLE card.combo_cards (
  combo_id          text NOT NULL REFERENCES card.combos(id) ON DELETE CASCADE,
  oracle_id         text NOT NULL,
  quantity          integer NOT NULL DEFAULT 1,
  must_be_commander boolean NOT NULL DEFAULT false,
  PRIMARY KEY (combo_id, oracle_id)
);
CREATE INDEX combo_cards_oracle ON card.combo_cards (oracle_id);

CREATE TABLE card.data_versions (
  source          text PRIMARY KEY,          -- oracle_cards | default_cards | oracle_tags | rulings | spellbook
  bulk_updated_at text,                      -- the source's own updated_at string
  records         integer,
  loaded_at       timestamptz NOT NULL DEFAULT now()
);

-- +goose Down
DROP TABLE IF EXISTS card.data_versions, card.combo_cards, card.combos, card.rulings,
  card.card_oracle_tags, card.oracle_tags, card.card_names, card.printings, card.cards;
