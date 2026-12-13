-- Roles and schemas. One role per service; a service writes only its own schema.
-- Passwords come from .env through goose ENVSUB (which is why there is no DO $$ block here).
-- +goose Up
-- +goose ENVSUB ON
CREATE ROLE ingest_rw   LOGIN PASSWORD '${INGEST_DB_PASSWORD}';
CREATE ROLE carddb_ro   LOGIN PASSWORD '${CARDDB_DB_PASSWORD}';
CREATE ROLE importer_rw LOGIN PASSWORD '${IMPORTER_DB_PASSWORD}';
CREATE ROLE analysis_rw LOGIN PASSWORD '${ANALYSIS_DB_PASSWORD}';
CREATE ROLE api_rw      LOGIN PASSWORD '${API_DB_PASSWORD}';
-- +goose ENVSUB OFF
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE SCHEMA card;
CREATE SCHEMA ingest;
CREATE SCHEMA importer;
CREATE SCHEMA app;
CREATE SCHEMA analysis;

-- +goose Down
DROP SCHEMA IF EXISTS analysis CASCADE;
DROP SCHEMA IF EXISTS app CASCADE;
DROP SCHEMA IF EXISTS importer CASCADE;
DROP SCHEMA IF EXISTS ingest CASCADE;
DROP SCHEMA IF EXISTS card CASCADE;
DROP ROLE IF EXISTS ingest_rw, carddb_ro, importer_rw, analysis_rw, api_rw;
