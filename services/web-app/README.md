# web-app

The Next.js front end. It only talks to `hub-api-server`, through `/api/...`.

```bash
pnpm install
pnpm dev          # localhost:3000, or the next free port. Uses the LIVE API on port 8000: changes are real
pnpm test:e2e     # browser tests, on a mock API
pnpm typecheck
pnpm lint
pnpm gen:api      # types from contracts/hub-api-server.yaml; scripts/gen.sh runs this too
```

- `src/app/`: routes. Pages are thin.
- `src/components/<feature>/`: the code behind them.
- `src/api/`: the typed API client. `schema.d.ts` is generated.
- `mock/`: the mock API for tests. A new API field must be added here too.
- `tests/`: browser tests. `tests-live/`: checks and screenshots against the running app.

More in the [developer guide](../../docs/developer-guide.md), section 5.
