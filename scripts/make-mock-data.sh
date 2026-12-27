#!/usr/bin/env bash
# Regenerate services/web-app/mock/data/*.json from a real analysis of the Korvold sample deck.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT_W="$(pwd -W 2>/dev/null || pwd)"
bash scripts/test-db.sh mtg_test_mock
MSYS_NO_PATHCONV=1 docker compose -f docker-compose.yml -f docker-compose.dev.yml run --rm --no-deps \
  -v "$ROOT_W/services/web-app/mock:/mock" -v "$ROOT_W/scripts/make_mock_data.py:/app/make_mock_data.py:ro" \
  -e DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_mock \
  deck-analysis-service python /app/make_mock_data.py
