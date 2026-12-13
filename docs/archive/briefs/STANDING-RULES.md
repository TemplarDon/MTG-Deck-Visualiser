# Standing rules for every build agent

You are one of several agents building MTG Deck Visualiser MVP1 in parallel. Each agent works in its own
git worktree on its own branch and owns a few paths. Follow these rules exactly.

1. **Write only inside the paths listed under "You own"** in your brief. Read anything.
2. **Never edit** `contracts/`, `migrations/`, `rules/`, `fixtures/`, `scripts/`, `docker-compose.yml`,
   `go/go.mod`, `go/go.sum`, `go/internal/gen/`, `go/internal/platform/`, `py/common/`,
   `py/analysis/types.py`, `py/analysis/rules.py`, `py/*/requirements.txt`, or another agent's paths.
   If one of them looks wrong or is missing something you need, STOP and report it. Do not work around it.
3. **No new dependencies.** Use only what is already in `go/go.mod` or your service's `requirements.txt`.
   If you need another one, STOP and report it.
4. **Docker rules** (all services share one Compose project, `mtg-deck-visualiser`, so be careful):
   - Allowed: `docker compose up -d --wait db`, `docker compose run --rm --no-deps <service> <command>`,
     `docker compose exec -T db psql ...` against YOUR test database only, `bash scripts/test-db.sh <your test db>`.
   - Never run `docker compose up` for any other service, `docker compose down`, `docker compose build`,
     anything with `-v`/`--volumes`, or `docker system prune`.
   - Run every command from the root of your worktree, so bind mounts pick up your code.
5. **Use your own test database**, named in your brief (`mtg_test_<agent>`). Create or reset it with
   `bash scripts/test-db.sh mtg_test_<agent>`. Never write to the `mtg` database.
6. **No network calls in tests.** Use the fixtures in `fixtures/`. Live calls to Scryfall, Archidekt or
   Commander Spellbook are only for the orchestrator.
7. **Shell:** this is Windows with Git Bash. Use forward slashes. Go runs on the host (`cd go && go test ...`).
   Python runs only inside its container (`docker compose run --rm --no-deps <service> pytest ...`);
   never use the host Python.
8. **Acceptance:** run every acceptance command in your brief and make them pass. If one still fails after
   two honest fix attempts, STOP and report what fails and why. Never weaken, skip or delete a required test
   to make it pass.
9. **Commit** on your branch: `git add <your paths>` then `git commit -m "mvp1(<agent-id>): <summary>"`.
   Do not push, merge, rebase or switch branches.
10. **Final report**, in this order:
    1. `DONE` or `BLOCKED`
    2. Files created or changed
    3. The final output of each acceptance command (the last ~20 lines is enough)
    4. Anything you were unsure about, assumptions you made, and anything in the contracts or rules that looks wrong

Keep code plain and readable: small functions, clear names, a short docstring or comment on anything that
isn't obvious. No clever abstractions.
