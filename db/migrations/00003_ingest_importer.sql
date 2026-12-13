-- +goose Up
CREATE TABLE ingest.ingest_runs (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  source      text NOT NULL,                  -- scryfall | tags | spellbook | all
  trigger     text NOT NULL DEFAULT 'manual', -- manual | schedule | startup | api
  status      text NOT NULL CHECK (status IN ('running', 'success', 'failed', 'skipped')),
  counts      jsonb NOT NULL DEFAULT '{}',    -- {"cards": 34664, "game_changers": 53, ...}
  error       text,
  started_at  timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz
);

CREATE TABLE importer.fetch_cache (
  id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
  url         text NOT NULL,                  -- the API url that was fetched
  site        text NOT NULL,                  -- archidekt
  http_status integer NOT NULL,               -- 0 when no response arrived
  body        text,
  fetched_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX fetch_cache_url ON importer.fetch_cache (url, fetched_at DESC);

-- +goose Down
DROP TABLE IF EXISTS importer.fetch_cache;
DROP TABLE IF EXISTS ingest.ingest_runs;
