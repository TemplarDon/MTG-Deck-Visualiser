#!/usr/bin/env bash
# Run every test: Python services, Go, then the web app (types, lint, browser tests).
#   bash scripts/test-all.sh
# Needs Docker Desktop, Go and pnpm. Each suite gets a fresh test database, so none sees another's leftovers.
# The live data in the "mtg" database is not touched.
set -uo pipefail
cd "$(dirname "$0")/.."
PW="${POSTGRES_PASSWORD:-dev_postgres}"
FAILED=()

fresh_db() { bash scripts/test-db.sh "$1" >/dev/null; }

run() {  # run <name> <command...>
  echo "== $1"
  local name="$1"; shift
  "$@" || FAILED+=("$name")
}

py_tests() {  # py_tests <service> <database>
  fresh_db "$2" && MSYS_NO_PATHCONV=1 docker compose -f docker-compose.yml -f docker-compose.dev.yml run --build --rm --no-deps \
    -e "TEST_DATABASE_URL=postgres://postgres:$PW@db:5432/$2" "$1" python -m pytest -q -p no:cacheprovider
}

go_tests() {  # go_tests <database> <packages...>
  local db="$1"; shift
  fresh_db "$db" && TEST_DATABASE_URL="postgres://postgres:$PW@127.0.0.1:5432/$db?sslmode=disable" go test "$@"
}

web() { (cd services/web-app && pnpm "$@"); }

run "analysis" py_tests deck-analysis-service mtg_test_analysis
run "ai-gateway" py_tests ai-gateway-service mtg_test_llm
run "ingest" py_tests card-data-ingest-service mtg_test_ingest
run "cards-database" go_tests mtg_test_carddb ./services/cards-database/...
run "hub-api-server" go_tests mtg_test_hub ./services/hub-api-server/...
run "deck-import-service" go_tests mtg_test_importer ./services/deck-import-service/... ./libs/...
run "web types" web typecheck
run "web lint" web lint
run "web browser tests" web test:e2e

if [ ${#FAILED[@]} -gt 0 ]; then
  echo "FAILED: ${FAILED[*]}"
  exit 1
fi
echo "All tests passed."
