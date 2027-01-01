# Moving live to Railway

Jan 1, 2027. Plan, not built. The other option is [one Azure VM](azure-deploy-plan.md); Donovan picks one of the two. Like the Azure plan, it comes after [MVP5 step 5.1](mvp5-dev-split-plan.md).

## Goal

Live runs on Railway instead of Donovan's PC, at the same address, behind the same Cloudflare login, for about $5-8 a month. Railway builds each service from this repo when `main` changes, after the tests pass in GitHub Actions. Donovan's PC keeps only the dev copy.

## Azure or Railway

| | Azure VM ([plan](azure-deploy-plan.md)) | Railway (this plan) |
| --- | --- | --- |
| **Cost a month** | About $19, $16 on a 1-year plan | About $5-8 (the $5 Hobby fee includes $5 of use) |
| Shape | One VM running the same `docker-compose.yml` | 11 Railway services in one project (Postgres included), on a private network |
| Who builds the images | GitHub Actions, into ACR | Railway, from the repo. ACR is not used |
| Code changes | Image names in compose | Listen on IPv6, allow Railway's internal names in two host checks, image names not needed |
| Looking after the server | Ubuntu updates, Docker, disk space, swap | None |
| Memory limit | 1 GiB plus swap, fixed | Each service takes what it needs, billed per second |
| Database backups | Daily dump, copied to Blob storage | Daily dump, copied off Railway (volume backups need the $20 Pro plan) |
| Deploy and roll back | Pipeline with approval; run it with an older SHA | Automatic after tests pass; "Redeploy" an older deployment in the dashboard |
| Changing the setup later | Full control of the machine | Limited to what Railway offers |
| Dev copy in the cloud later | Another VM | A second Railway environment, at about the same cost again |

**ACR does not fit Railway.** On the Hobby plan Railway deploys from the repo or from public images; deploying from a private registry such as ACR is reported to need the Pro plan ($20 a month, not confirmed on Railway's own pages). Railway builds the images itself, so no registry is needed at all.

## The services

Railway can read a compose file dropped onto the project canvas, but it is reported to import only services that use ready-made images, not ones with `build:`. So the 11 services are created by hand, once: Postgres from Railway's template, `cloudflared` from its image, and the rest from this repo.

| Railway service | Built from | Volume | Public | Notes |
| --- | --- | --- | --- | --- |
| `db` | Railway's Postgres template | Its own | No | Turn off the TCP proxy, so it has no public address |
| `migrate` | `db/migrations/Dockerfile` | | No | Restart policy "never": it runs, applies the migrations and stops. Redeploys when `db/migrations/**` changes |
| `card-data-ingest-service` | `services/card-data-ingest-service/Dockerfile` | `/data/bulk`, 2 GB | No | Keeps its own weekly schedule |
| `cards-database` | `services/cards-database/Dockerfile` | | No | |
| `deck-import-service` | `services/deck-import-service/Dockerfile` | | No | |
| `deck-analysis-service` | `services/deck-analysis-service/Dockerfile` | | No | |
| `ai-gateway-service` | `services/ai-gateway-service/Dockerfile` | | No | |
| `hub-api-server` | `services/hub-api-server/Dockerfile` | | No | |
| `web-app` | `services/web-app/Dockerfile`, root directory `services/web-app` | `/data/card-images`, 1 GB | No | |
| `cloudflared` | Image `cloudflare/cloudflared:2026.12.2` | | No | The only way in; the tunnel route points at `http://web-app.railway.internal:3000` |
| `backup` | A small Dockerfile in the repo | | No | Cron service, daily; see Backups |

**No service gets a Railway domain.** A public `*.up.railway.app` address would skip the Cloudflare login, since the app has no login of its own. Everyone comes in through the tunnel, as today.

Each service built from the repo gets, in its settings:

- **Builder:** Dockerfile, with the Dockerfile path above, measured from the repo root. The Go and Python Dockerfiles expect the repo root as their build folder, as in compose.
- **Watch paths**, so a change rebuilds only what it touches. For example `services/hub-api-server/**`, `libs/go-platform/**`, `contracts/**` and `go.mod` for the hub. The Python services also watch `libs/` and `config/rules/**`.
- **Region:** Singapore.

Settings go in the dashboard. Railway's `railway.json` files are reported to be giving way to a newer `.railway/railway.ts` format, so this plan does not build on either until that settles.

## Settings

Railway keeps each service's settings as variables; one service can refer to another's with `${{db.PGHOST}}` and similar. The values are the ones in `docker-compose.yml`, with the service names changed to Railway's internal names:

| Was | On Railway |
| --- | --- |
| `http://hub-api-server:8000` | `http://hub-api-server.railway.internal:8000` |
| `http://cards-database:8002`, and the others | `http://<service>.railway.internal:<port>` |
| `postgres://ingest_rw:...@db:5432/mtg` | `postgres://ingest_rw:...@${{db.RAILWAY_PRIVATE_DOMAIN}}:5432/mtg` |

- **`PORT`** is set for each service to its port today (8000-8005, 3000), so the internal addresses stay the same.
- **New passwords** for the database roles and a **new tunnel token**, kept as Railway variables. They never go in the repo.
- **`API_URL` for `web-app` must be set before its build.** The web app's `/api` forwarding is fixed when it is built (`next.config.ts`). Railway passes variables to the build for every `ARG` in a Dockerfile, so setting `API_URL` on the service is enough.
- **The database name** `mtg`: Railway's template makes a database called `railway`. Either set the template's database name to `mtg`, or use `railway` in every URL.
- `TZ=Asia/Singapore` for the card import, the AI settings for the AI gateway, and `PUBLIC_HOSTNAME=mtg-ai.tamagodon.com` for the web app and hub.

## Changes in this repo

1. **Listen on IPv6.** Railway's private network is IPv6 only, so a service listening on `0.0.0.0` can't be reached from the others.
   - The three Python Dockerfiles change `--host 0.0.0.0` to `--host ${HOST:-0.0.0.0}`, and Railway sets `HOST=::`. On Linux `::` takes IPv4 too.
   - The web app: set `HOSTNAME=::` on Railway. Its Dockerfile already reads it.
   - The Go services listen on `:port`, which already covers both.
2. **Host checks.** The hub (`api/guard.go`) and the web app (`src/proxy.ts`) refuse any Host name they don't know, to stop DNS rebinding. On Railway the hub is called as `hub-api-server.railway.internal`, and the web app as `web-app.railway.internal` by the tunnel. Both get an optional `INTERNAL_HOSTNAMES` setting, a comma-separated list, empty by default, so nothing changes on the PC or on an Azure VM.
3. **Backup service.** A Dockerfile with `postgres:16` and a script: dump the `app` and `llm` schemas, upload the file off Railway, exit. Railway runs it as a cron service once a day.
4. **`.github/workflows/test.yml`**: `bash scripts/test-all.sh` on every push and pull request. Each Railway service has "Wait for CI" on, so a failing test stops the deploy.
5. **Developer guide:** how live is deployed and rolled back, and that `up -d --build` on the PC is for dev only.

## Backups

Volume backups on Railway need the Pro plan, so the daily dump stays, and goes somewhere off Railway:

| Where | Cost | Notes |
| --- | --- | --- |
| Azure Blob storage | Cents | Donovan already has the Azure account. Upload with `azcopy` and a write-only SAS token for one container, with a 90-day lifecycle rule |
| Cloudflare R2 | $0 up to 10 GB | Already used for the domain. Upload with any S3 tool |

A restore from the chosen place is tried once before the move.

## Cost

Railway Hobby is $5 a month, which includes $5 of use. Use is billed per second: RAM $10 per GB a month, CPU $20 per vCPU a month, volumes $0.15 per GB a month, outbound data $0.05 per GB.

| Item | About per month |
| --- | --- |
| RAM, about 0.42 GB in use (the services plus Postgres, measured on the PC) | $4.20 |
| CPU, mostly idle, short bursts for analysis and the weekly import | $1-2 |
| Volumes: database about 1 GB, bulk cache 1 GB, card images under 0.5 GB | $0.40 |
| Outbound data (pages and card images through the tunnel) | Under $0.50 |
| Backup uploads | Cents |
| **Use** | **About $6-7** |
| **Bill** (the $5 fee covers the first $5) | **About $6-8** |

Set a usage limit in Railway's billing settings at $10, so a runaway service stops instead of billing on. The numbers come from Railway's docs and the memory measured on the PC; the first month's bill is the real check.

## One-time Railway setup

1. Railway account on the Hobby plan, linked to GitHub with access to this repo only. Set the usage limit.
2. New project `mtg-live`, region Singapore. If Singapore is not offered on Hobby, the nearest region, and note it.
3. Add Postgres from Railway's template. Turn off its public TCP proxy. Set the database name.
4. Add the services in the table above, each from this repo, with builder, Dockerfile path, watch paths and restart policy.
5. Add the volumes to `card-data-ingest-service` and `web-app`.
6. Set every service's variables (see Settings). No public domains.
7. In Cloudflare, make a **new** tunnel for Railway. Put its token on the `cloudflared` service. Do not add its route yet.
8. Turn on "Wait for CI" on every service once `test.yml` is in the repo.

## Moving live

1. Finish 5.1, so the PC has a dev copy that does not need live.
2. Deploy everything with the tunnel's route still missing, so nobody can reach it. `migrate` builds the empty schemas, and the card import downloads the card data (about 400 MB, a few minutes). Check each service's logs.
3. Freeze live: tell the friends, then take a fresh dump on the PC.
4. Restore the `app` and `llm` schemas into Railway's database with `pg_restore`, through `railway connect` or a short-lived TCP proxy that is turned off again afterwards. Restoring over a database that already has empty schemas has not been tried; try it first with a copy.
5. Check through Railway's shell (`railway ssh`) or the logs: deck count matches the PC, a deck opens, the chat answers.
6. Switch over: add the new tunnel's route for `mtg-ai.tamagodon.com` and remove the old tunnel's route. Cloudflare Access stays as it is.
7. Stop live on the PC. Keep its volumes for two weeks as a fallback, then remove them.

## Checks before calling it done

- An email not on the Access list gets no code, as today.
- No service has a Railway domain or a TCP proxy, the database included.
- A push to `main` with a failing test deploys nothing; with passing tests it deploys only the services whose files changed.
- Redeploying an older deployment puts the older version back.
- A backup appears off Railway each day, and one has been restored into a scratch database.
- The first full month's bill is under $10.

## Build order

| Step | What | Done when | Effort |
| --- | --- | --- | --- |
| R.1 | IPv6 listening and `INTERNAL_HOSTNAMES`, with tests | Everything still works on the PC with no new settings | S |
| R.2 | `test.yml` | Tests run on every push | S |
| R.3 | Railway project, Postgres and the other 10 services, no tunnel route | An empty stack runs on Railway with card data, and no service is public | M |
| R.4 | Backup service and off-site copy, and a test restore | A dump restored from the off-site copy matches the PC | S |
| R.5 | Move live and switch the tunnel | The address serves Railway, and the PC runs dev only | S |
| R.6 | Developer guide and README | The guide says how live is deployed, rolled back and restored | S |

Each step is its own commit. Live on the PC keeps running unchanged until R.5.

## Open questions

- Is the Singapore region offered on Hobby? Older Railway posts said regions were Pro only; newer pages say Hobby can choose.
- Does Railway's compose import now handle `build:`? If so, step R.3 is quicker, but the settings still need checking one by one.
- Backups to Azure Blob storage or Cloudflare R2?
- If Railway's settings move to `.railway/railway.ts`, keep the service settings in the repo that way once it is stable.
