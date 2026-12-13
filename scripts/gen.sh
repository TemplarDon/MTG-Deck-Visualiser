#!/usr/bin/env bash
# Regenerate every file derived from contracts/. Run after changing a contract.
# A clean run on an unchanged tree must leave `git status` clean.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT_W="$(pwd -W 2>/dev/null || pwd)"

# Go: oapi-codegen (configs in libs/go-contracts/*/cfg.yaml)
G="go run github.com/oapi-codegen/oapi-codegen/v2/cmd/oapi-codegen@v2.9.0"
gen_go() { $G -config "libs/go-contracts/$1/cfg.yaml" "contracts/$2.yaml"; }
gen_go commonapi common
gen_go carddbapi cards-database
gen_go importerapi deck-import-service
gen_go analysisapi deck-analysis-service
gen_go ingestapi card-data-ingest-service
gen_go llmapi ai-gateway-service
gen_go publicapi hub-api-server
go build ./libs/... ./services/hub-api-server/... ./services/cards-database/... ./services/deck-import-service/...

# Python: Pydantic models into libs/python-common/mtg_common
MSYS_NO_PATHCONV=1 docker run --rm -v "$ROOT_W/contracts:/c:ro" -v "$ROOT_W/libs/python-common/mtg_common:/out" python:3.12-slim sh -c '
  pip install -q datamodel-code-generator==0.111.0 2>/dev/null
  for pair in analysis:deck-analysis-service ingest:card-data-ingest-service llm:ai-gateway-service; do
    s=${pair%%:*}
    datamodel-codegen --input /c/${pair##*:}.yaml --input-file-type openapi --output /out/${s}_models.py \
      --output-model-type pydantic_v2.BaseModel --target-python-version 3.12 --use-standard-collections \
      --use-union-operator --field-constraints --use-double-quotes --disable-timestamp 2>/dev/null
  done'

# TypeScript: types for the web app
if [ -f services/web-app/package.json ]; then
  ( cd services/web-app && pnpm exec openapi-typescript ../../contracts/hub-api-server.yaml -o src/api/schema.d.ts )
fi
echo "gen done"
