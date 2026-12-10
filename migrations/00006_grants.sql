-- Who may touch what. Runs after every table exists.
-- +goose Up
GRANT USAGE, CREATE ON SCHEMA card TO ingest_rw;
GRANT ALL ON ALL TABLES IN SCHEMA card TO ingest_rw;
GRANT USAGE ON SCHEMA ingest TO ingest_rw;
GRANT ALL ON ALL TABLES IN SCHEMA ingest TO ingest_rw;

GRANT USAGE ON SCHEMA card TO carddb_ro, analysis_rw;
GRANT SELECT ON ALL TABLES IN SCHEMA card TO carddb_ro, analysis_rw;

GRANT USAGE ON SCHEMA importer TO importer_rw;
GRANT ALL ON ALL TABLES IN SCHEMA importer TO importer_rw;

GRANT USAGE ON SCHEMA analysis TO analysis_rw;
GRANT ALL ON ALL TABLES IN SCHEMA analysis TO analysis_rw;

GRANT USAGE ON SCHEMA app TO api_rw;
GRANT ALL ON ALL TABLES IN SCHEMA app TO api_rw;

-- +goose Down
REVOKE ALL ON ALL TABLES IN SCHEMA app FROM api_rw;
REVOKE ALL ON ALL TABLES IN SCHEMA analysis FROM analysis_rw;
REVOKE ALL ON ALL TABLES IN SCHEMA importer FROM importer_rw;
REVOKE ALL ON ALL TABLES IN SCHEMA card FROM carddb_ro, analysis_rw, ingest_rw;
REVOKE ALL ON ALL TABLES IN SCHEMA ingest FROM ingest_rw;
