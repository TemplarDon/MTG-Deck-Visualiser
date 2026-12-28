# MVP5 step 5.1: a dev copy of the app

Dec 28, 2026. Plan, not built. Part of [MVP5](mvp3-mvp4-plan.md).

## Goal

Build and try anything, accounts most of all, without being able to touch live data or spend AI money by accident. Live will later move off Donovan's PC, so the split must not depend on both being on one computer.

## Today

| | Shared between dev and live |
| --- | --- |
| Database server | One server. Tests use their own `mtg_test_*` databases on it |
| `pnpm dev` | Talks to the live app. Imports, deletes and chat messages are real |
| `docker-compose.dev.yml` | Same project as live, so its containers join the live network and use the live database unless told otherwise |
| `check-suggestions`, `tune-power` | Read saved decks from live |
| `.env` | One file, with the AI key and the tunnel token |

## The split

The dev copy becomes a Docker project of its own, `mtg-dev`. Docker then gives it its own containers, network and storage. This was checked with `docker compose config`, which starts nothing.

| | Live | Dev |
| --- | --- | --- |
| Project | `mtg-deck-visualiser` | `mtg-dev` |
| Started with | `docker compose up -d --build` | `bash scripts/dev up` |
| Web page | localhost:3000, and the tunnel | localhost:3200 |
| API | 8000 | 8200 |
| Database server | port 5432 | port 5433, separate storage and passwords |
| Code | Built into the images | Linked from this folder |
| Settings | `.env` | `.env.dev`, optional: it starts without one |
| AI | Real | Fake. Real only with a separate `DEV_LLM_API_KEY` |
| Tunnel and daily backup | Yes | Never |
| Memory in use | About 0.4 GB | About the same again, only while it is on |

**The project name sits inside `docker-compose.dev.yml`.** Any command that includes that file goes to dev, even when `scripts/dev` is not used. Today the same command would replace live containers.

## Data in dev

- **Cards:** the full card data, downloaded once from Scryfall and Commander Spellbook into dev's own storage (about 400 MB). The 213 sample cards are too few to judge suggestions or the chat.
- **Decks:** made-up ones and the public Archidekt sample: a full deck, an unfinished deck, and one with an AI-made keyword. Later also test accounts, each with its own decks.
- **Never live data.** Decks, chats and accounts are not copied over. A problem that only shows with live data is looked at case by case, with Donovan's OK.
- `bash scripts/dev reset` wipes dev's decks and loads the made-up ones again. It keeps the card data.

## Commands

| Command | Does |
| --- | --- |
| `bash scripts/dev up` | Starts dev, and loads cards and decks the first time |
| `bash scripts/dev down` | Stops it and keeps its data |
| `bash scripts/dev reset` | Fresh made-up decks |
| `bash scripts/dev check` | Proves that dev and live are apart, see below |

`pnpm dev`, `test-all.sh`, `test-db.sh`, `make-mock-data.sh`, `check-suggestions` and `tune-power` all move to dev. The last two get a `--live` option for reading live decks on purpose.

## How we prove it

`scripts/dev check` fails unless all of these hold:

1. No container, network or storage belongs to both projects.
2. No dev container has the live AI key or the tunnel token.
3. Dev's passwords are refused by the live database server.
4. The database that dev uses is the one on port 5433.

When it is built, one more test: count the rows in live's deck, chat and AI tables, then run every test, a reset, an import and a delete in dev, and count again. The counts must match, with nobody using live meanwhile.

This stops accidents. It does not stop somebody on this PC who sets out to reach live, since its database password is still the public default.

## Build order

| Step | What | Done when | Effort |
| --- | --- | --- | --- |
| 5.1.1 | `mtg-dev` project, `scripts/dev up`, `down` and `check` | Dev runs beside live, and the check passes | S |
| 5.1.2 | Card data, made-up decks, `reset`, and a fake AI that also answers the chat | Every page works in dev with no AI cost | M |
| 5.1.3 | Tests, scripts and `pnpm dev` move to dev | All tests pass with live switched off | S |
| 5.1.4 | Developer guide and README | The guide says which command touches what | S |

Each step is its own commit. Live is not rebuilt or restarted for any of them.

## For the accounts step

- **Browsers share cookies between ports.** Dev and live are both on `localhost`, so logging in to one could log you out of the other. The login cookie needs a different name in each.
- **Kratos** is added to dev first and reaches live only when accounts are ready.
- **The move off this PC** then needs new settings, a restored backup, and somewhere to keep the built images. Live's settings must hold no paths or addresses of this PC by then.
