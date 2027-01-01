# Moving live to Azure

Dec 31, 2026. Plan, not built. The other option is [Railway](railway-deploy-plan.md), which has the side-by-side comparison; Donovan picks one of the two (Jan 1, 2027). Comes after [MVP5 step 5.1](mvp5-dev-split-plan.md), so live data never sits in only one place while it moves.

## Goal

Live runs on one small Azure VM instead of Donovan's PC, at the same address, behind the same Cloudflare login, for as little as the cost section allows: about $16 a month on a 1-year savings plan, which is over the US$10 aim (see Cost). A push to `main` builds the images in GitHub Actions, stores them in Azure Container Registry (ACR) and updates the VM. Donovan's PC keeps only the dev copy.

## Decided (Donovan, 2026-12-31), if Azure is chosen

| | Choice | Not chosen |
| --- | --- | --- |
| Host | Azure, or [Railway](railway-deploy-plan.md): still open | Oracle's free VM |
| Shape | One VM running the same `docker-compose.yml` | Container Apps: billed by reserved size, about $40-55 a month always on, or slow first loads when scaled to zero |
| VM size | **B2pts v2**: Arm, 2 vCPU, 1 GiB | B2ts v2 (Intel, $9.64), the 4 GiB sizes ($31-39), Spot |
| Images | Built by GitHub Actions on `ubuntu-24.04-arm`, stored in ACR (kept over GHCR on 2026-12-31, accepting about $5 a month) | Building on the VM: 1 GiB is too little for the web app build. GHCR, GitHub's free registry |
| Pipeline | GitHub Actions, the same idea as GitLab CI/CD | |

## What the app needs

Measured on Donovan's PC on 2026-12-31:

| | Size |
| --- | --- |
| Memory, all 10 containers idle | About 370 MB |
| Database | 588 MB, of which 521 MB is card data |
| `bulk-cache` volume (Scryfall and Spellbook downloads) | 924 MB |
| `card-images` volume | 42 MB, grows as decks are viewed |

The weekly card import reads the big files a piece at a time (`ingest/scryfall.py`, `ingest/spellbook.py`), so it does not need much memory. All base images (`python:3.12-slim`, `golang:1.26-alpine`, `node:24-alpine`, distroless, `postgres:16`, cloudflared) come in Arm versions, and every Python package has Arm wheels. Building for Arm has not been tried yet.

## Cost

The Azure account has been used before, so there are no free offers: no free VM hours, no 12 months of free disk or IP, and no starting credit. Everything below is pay-as-you-go unless it says otherwise. VM prices are from the Azure price list Donovan checked on 2026-12-31; the rest are US list prices, and Singapore is usually a little higher.

| Item | Pay as you go | Notes |
| --- | --- | --- |
| B2pts v2 VM | $7.74 | $5.18 on a 1-year savings plan, $3.40 on a 3-year plan |
| OS disk, 32 GB Standard SSD | About $2.40 | Standard HDD is about $1.50 but slow for Postgres |
| Public IP (Standard, static) | About $3.65 | Gives the VM its outbound internet access; see below |
| ACR Basic (10 GB included) | About $5.00 | GHCR does the same for $0 on a public repo |
| Blob storage for backups | Cents | 90 days of daily dumps is well under 1 GB |
| Outbound data | $0 | The first 100 GB a month are free on every account |
| GitHub Actions | $0 | The repo is public |

| Mix | Per month |
| --- | --- |
| Everything pay as you go, with ACR | **About $19** |
| Pay as you go, GHCR in place of ACR | About $14 |
| 1-year savings plan, with ACR | About $16 |
| 1-year savings plan, GHCR | **About $11** |
| 3-year savings plan, GHCR | About $9.50 |
| 1-year savings plan, GHCR, no public IP | About $7.60 |

**With ACR kept (decided), the total stays over $10:** about $19 pay as you go, $16 on a 1-year plan, and about $11 at the lowest (3-year plan, no public IP). Under $10 would need GHCR in place of ACR.

- **ACR, not GHCR (Donovan, 2026-12-31).** ACR is the biggest item after the VM. GHCR would have done the same job for $0, and remains the fallback if the cost has to come down.
- **Savings plan.** A commitment to spend a fixed amount an hour on compute for 1 or 3 years, paid even if the VM is removed. Worth it only once the VM has run for a few weeks and its size is settled.
- **Public IP.** Azure is ending the automatic outbound internet access that VMs used to get; new networks have to choose a way out. A public IP is the cheapest choice (a NAT gateway is about $32 a month). To check during A.3: whether a subnet can still be created with default outbound access turned on, which would make the IP unneeded. The VM needs outbound access for Scryfall, Spellbook, the AI provider, image pulls and the tunnel.

Check every price in the Azure calculator for the chosen region before creating anything, and set the budget alert first.

## How it fits together

```
GitHub (push to main)
  └─ Actions: test → build 8 Arm images → push to ACR → tell the VM to update
                                              │
Azure, one resource group                     ▼
  ├─ ACR  <────── pull (VM's managed identity, AcrPull role)
  ├─ VM B2pts v2, Ubuntu 24.04 Arm, Docker
  │    └─ docker compose: db, migrate, 6 services, web-app, cloudflared, backup
  │         └─ backup → /opt/mtg/data/backups → copied daily to Blob storage
  └─ Storage account (Blob) for backups
Cloudflare: Access login → Tunnel → web-app (unchanged, outbound only)
```

- **No inbound ports.** The network security group (NSG) blocks everything coming in, SSH included. Commands reach the VM through `az vm run-command`, which goes through Azure's own API. SSH is opened for one IP address only when needed, or later through the Cloudflare tunnel.
- **No passwords in GitHub.** GitHub logs in to Azure with OpenID Connect (OIDC): a federated credential on an app registration that trusts only this repo's `main` branch and the `live` environment. The VM pulls from ACR with its own managed identity.
- **Region:** Southeast Asia (Singapore), next to Donovan and his friends, if B2pts v2 is offered there.

## Changes in this repo

1. **Image names in `docker-compose.yml`.** Each built service gets `image: ${REGISTRY:-mtg}/<service>:${TAG:-local}` next to its `build:`. On the PC nothing changes: `up -d --build` builds and names the images locally. On the VM `.env` sets `REGISTRY` and `TAG`, and it runs `docker compose pull` then `up -d --no-build`. To try: that compose does not need the build folders when it is not building. If it does, the VM gets a small `docker-compose.azure.yml` override instead.
2. **Backups to Blob storage.** After each dump the backup service, or a timer on the VM, copies it to Blob storage with `azcopy`, signed in as the VM's managed identity. A lifecycle rule deletes copies after 90 days. A restore from Blob storage is tried once before the move.
3. **`.github/workflows/live.yml`**, the pipeline below. Also `.github/workflows/test.yml` for pull requests, since the developer guide says there is no CI yet.
4. **`scripts/azure-setup.sh`**: the one-time `az` commands below, so the setup can be repeated or read later.
5. **Developer guide:** how live is deployed now, how to roll back, and that `up -d --build` on the PC is for dev only.

## The pipeline

Jobs run in this order, like GitLab stages:

| Job | Runner | Does |
| --- | --- | --- |
| `test` | `ubuntu-24.04` | `bash scripts/test-all.sh` (Docker, Go and pnpm are on GitHub's runners) |
| `build` (matrix of 8) | `ubuntu-24.04-arm` | `azure/login` with OIDC, `az acr login`, then `docker/build-push-action` for one image, tagged with the commit SHA and `latest` |
| `deploy` | `ubuntu-24.04` | Environment `live`, set to need Donovan's approval. Runs `az vm run-command invoke` on the VM: write `TAG=<sha>` to `.env`, `docker compose pull`, `docker compose up -d --no-build`, then `docker image prune -f` |
| `check` | `ubuntu-24.04` | Calls `/health` on the VM through `run-command`, and fails the run if the stack is not healthy |

The eight images: `hub-api-server`, `cards-database`, `deck-import-service`, `deck-analysis-service`, `ai-gateway-service`, `card-data-ingest-service`, `web-app`, `migrate`. Builds use the GitHub Actions cache (`cache-from: type=gha`).

The workflow also gets a manual "Run workflow" button with a `tag` input. Running it with an older SHA is the rollback.

## One-time Azure setup

1. In the existing Azure account, set a **budget alert** at $10 a month on the subscription, with emails at 80% and 100%.
2. Resource group `mtg-live` in Southeast Asia.
3. **ACR** Basic, admin user off.
4. **VM** B2pts v2, Ubuntu 24.04 Arm, 32 GB Standard SSD, public IP, and an NSG with no inbound rules. System-assigned managed identity on, with the `AcrPull` role on the registry and `Storage Blob Data Contributor` on the backup container.
5. **cloud-init** on the VM: install Docker and the compose plugin, make a 2 GB swap file (the size has no temporary disk), create `/opt/mtg`, turn on automatic security updates.
6. **Storage account** with a private `backups` container and the 90-day lifecycle rule.
7. **App registration** for GitHub with a federated credential for this repo's `live` environment. Roles: `AcrPush` on the registry, and `Virtual Machine Contributor` on the VM only.
8. In GitHub: variables for the client, tenant and subscription IDs and the registry name; the `live` environment with Donovan as required reviewer.
9. On the VM: `/opt/mtg/docker-compose.yml` and `/opt/mtg/.env` with **new** database passwords (not the dev defaults), the AI settings, a **new** tunnel token, `REGISTRY`, `TAG`, `TZ=Asia/Singapore` and `COMPOSE_PROFILES=tunnel`. `.env` is written by hand once and never goes through GitHub.

## Moving live

1. Finish 5.1, so the PC has a dev copy that does not need live.
2. Run the pipeline once with the deploy job pointed at the empty VM. Start it **without** the tunnel profile, so nobody can reach it yet. `migrate` builds the empty schemas, and the card import downloads the card data (about 400 MB, a few minutes).
3. Freeze live: tell the friends, then take a fresh dump on the PC (`docker compose exec backup ...`, or wait for the daily one).
4. Copy the dump to Blob storage, then restore the `app` and `llm` schemas on the VM with `pg_restore`. Restoring over a database that already has empty schemas has not been tried; try it on the VM first with a copy.
5. Check on the VM, through `run-command`: deck count matches the PC, a deck opens, the chat answers.
6. Switch over: add the new tunnel's route for `mtg-ai.tamagodon.com` in Cloudflare and remove the old tunnel's route. Cloudflare Access stays as it is.
7. Stop live on the PC (`docker compose stop`). Keep its volumes for two weeks as a fallback, then remove them.

## Checks before calling it done

- An email not on the Access list gets no code, as today.
- A port scan of the VM's public IP shows nothing open.
- Memory after a week of use, and during a card import, stays under 1 GiB plus swap. If it does not, step up to B2pls v2 (4 GiB) and accept the cost, or cut memory first.
- A push to `main` reaches the VM with no manual step except the approval.
- Running the workflow with an older SHA puts the older version back.
- A backup appears in Blob storage each day, and one has been restored into a scratch database.

## Build order

| Step | What | Done when | Effort |
| --- | --- | --- | --- |
| A.1 | Image names in compose; build every image for Arm locally with `docker buildx --platform linux/arm64` | All 8 images build for Arm, and `up -d --build` on the PC still works | S |
| A.2 | `test.yml` and `live.yml` up to pushing images, with OIDC and ACR | A push to `main` puts 8 Arm images in ACR | M |
| A.3 | Azure setup script and the VM | An empty stack runs on the VM with card data and no tunnel | M |
| A.4 | Deploy, check and rollback jobs | A push updates the VM after approval, and an old SHA rolls it back | S |
| A.5 | Backups to Blob storage and a test restore | A dump restored from Blob storage matches the PC | S |
| A.6 | Move live and switch the tunnel | The address serves the VM, and the PC runs dev only | S |
| A.7 | Developer guide and README | The guide says how live is deployed, rolled back and restored | S |

Each step is its own commit. Live on the PC keeps running unchanged until A.6.

## Open questions

- Is B2pts v2 offered in Southeast Asia, and at what price? If not, which region is closest?
- A savings plan or not, and for how long, once the VM has run a few weeks? See the cost section.
- The burstable CPU baseline of B2pts v2: is it enough for a deck analysis plus the weekly import? To be watched in the Azure metrics during A.3.
- The card image copies stay on the VM disk. If Scryfall is far from Singapore too, first views stay slow as they are today.
