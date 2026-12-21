-- AI-made keywords can ground a proposal in Scryfall Oracle Tags as well as regex patterns. Each slug is a
-- card.oracle_tags slug, checked in code against card.card_oracle_tags before a keyword is stored.
-- +goose Up
ALTER TABLE llm.ai_keywords
  ADD COLUMN enabler_oracle_tags text[] NOT NULL DEFAULT '{}',
  ADD COLUMN payoff_oracle_tags  text[] NOT NULL DEFAULT '{}';

-- +goose Down
ALTER TABLE llm.ai_keywords
  DROP COLUMN payoff_oracle_tags,
  DROP COLUMN enabler_oracle_tags;
