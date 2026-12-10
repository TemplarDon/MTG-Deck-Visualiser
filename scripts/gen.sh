#!/usr/bin/env bash
# Regenerate every file derived from contracts/. Run after changing a contract.
# A clean run on an unchanged tree must leave `git status` clean.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT_W="$(pwd -W 2>/dev/null || pwd)"

# Go: oapi-codegen (configs in go/internal/gen/*/cfg.yaml)
( cd go
  G="go run github.com/oapi-codegen/oapi-codegen/v2/cmd/oapi-codegen@v2.9.0"
  $G -config internal/gen/commonapi/cfg.yaml ../contracts/common.yaml
  for p in carddb importer analysis ingest llm; do $G -config internal/gen/${p}api/cfg.yaml ../contracts/$p.yaml; done
  $G -config internal/gen/publicapi/cfg.yaml ../contracts/api.yaml
  go build ./... )

# Python: Pydantic models into py/common/mtg_common
MSYS_NO_PATHCONV=1 docker run --rm -v "$ROOT_W/contracts:/c:ro" -v "$ROOT_W/py/common/mtg_common:/out" python:3.12-slim sh -c '
  pip install -q datamodel-code-generator==0.111.0 2>/dev/null
  for s in analysis ingest llm; do
    datamodel-codegen --input /c/$s.yaml --input-file-type openapi --output /out/${s}_models.py \
      --output-model-type pydantic_v2.BaseModel --target-python-version 3.12 --use-standard-collections \
      --use-union-operator --field-constraints --use-double-quotes --disable-timestamp 2>/dev/null
  done'

# TypeScript: types for the web app
if [ -f web/package.json ]; then
  ( cd web && pnpm exec openapi-typescript ../contracts/api.yaml -o src/api/schema.d.ts )
fi
echo "gen done"
