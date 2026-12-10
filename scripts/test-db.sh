#!/usr/bin/env bash
# (Re)create a test database: all migrations, then fixtures/cards-mini.sql.
#   bash scripts/test-db.sh                 -> database mtg_test
#   bash scripts/test-db.sh mtg_test_carddb -> database mtg_test_carddb (each agent uses its own)
# Needs Docker Desktop running. Only touches the named test database.
# Connection strings for tests:
#   from the host (Go):  postgres://postgres:dev_postgres@127.0.0.1:5432/<name>?sslmode=disable
#   inside Compose (Py): postgres://postgres:dev_postgres@db:5432/<name>
set -euo pipefail
cd "$(dirname "$0")/.."
NAME="${1:-mtg_test}"
case "$NAME" in mtg_test*) ;; *) echo "test database name must start with mtg_test" >&2; exit 1 ;; esac
PW="${POSTGRES_PASSWORD:-dev_postgres}"
docker compose up -d --wait db >/dev/null
# Roles are cluster-wide; make sure the main database is migrated so they exist.
docker compose run --rm --no-deps migrate >/dev/null 2>&1 || true
docker compose exec -T db psql -q -U postgres -d mtg -c "DROP DATABASE IF EXISTS $NAME WITH (FORCE);" -c "CREATE DATABASE $NAME;"
# Re-run every migration on the test database, minus the CREATE ROLE lines (roles already exist).
docker compose run --rm --no-deps --entrypoint sh migrate -c "
  mkdir -p /tmp/m && cp /migrations/*.sql /tmp/m/ &&
  sed -i '/^CREATE ROLE/d' /tmp/m/*.sql &&
  goose -dir /tmp/m postgres 'postgres://postgres:$PW@db:5432/$NAME?sslmode=disable' up" > /tmp/test-db-migrate.log 2>&1   || { echo "migrations failed on $NAME:" >&2; tail -5 /tmp/test-db-migrate.log >&2; exit 1; }
docker compose exec -T db psql -q -v ON_ERROR_STOP=1 -U postgres -d "$NAME" < fixtures/cards-mini.sql >/dev/null
docker compose exec -T db psql -U postgres -d "$NAME" -tAc "SELECT '$NAME ready: ' || count(*) || ' cards' FROM card.cards"
