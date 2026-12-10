-- Owned by analysis.
-- +goose Up
CREATE TABLE analysis.mechanic_rules (
  rules_version text PRIMARY KEY,            -- first 12 hex chars of sha256(rules/keywords.yaml)
  body          jsonb NOT NULL,              -- the parsed YAML
  loaded_at     timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE analysis.card_mechanics (
  oracle_id     text NOT NULL,
  keyword       text NOT NULL,               -- keyword id from rules/keywords.yaml, e.g. sac_outlet
  role          text NOT NULL CHECK (role IN ('enabler', 'payoff')),
  source        text NOT NULL CHECK (source IN ('regex', 'oracle_tag')),
  rules_version text NOT NULL,
  PRIMARY KEY (oracle_id, keyword, role, source)
);
CREATE INDEX card_mechanics_keyword ON analysis.card_mechanics (keyword);

-- One current result per deck version; "result" validates against contracts/schemas/deck-analysis.json.
CREATE TABLE analysis.deck_analysis (
  deck_version_id bigint PRIMARY KEY,
  rules_version   text NOT NULL,
  data_version    text NOT NULL,
  result          jsonb NOT NULL,
  computed_at     timestamptz NOT NULL DEFAULT now()
);

-- +goose Down
DROP TABLE IF EXISTS analysis.deck_analysis, analysis.card_mechanics, analysis.mechanic_rules;
