# Shared rules for the three web agents (H, I, J)

Read this after `docs/briefs/STANDING-RULES.md`. It overrides rule 4 (Docker) and rule 7 (Python) for you: you don't use Docker
or Python at all.

## Setup in your worktree

`web/package.json` pins Node 24 through `devEngines`, so `pnpm` downloads and uses Node 24 for this project by itself
(the PC's global Node is 20). Always run scripts through `pnpm` (`pnpm exec ...`), never plain `node` or `npx`.

```
cd web
pnpm install --frozen-lockfile
pnpm exec playwright install chromium     # first time only; downloads the test browser
```

## How the web app is built

- Next.js 16 (App Router) in `web/`, TypeScript, plain CSS Modules. **No Tailwind, no UI kit, no new packages.**
  Next 16 differs from older versions: before using a Next API you're unsure of, check `web/node_modules/next/dist/docs/`.
- Pages are **client components** (`"use client"` at the top) that load data in `useEffect` with the typed client
  `web/src/api/client.ts` (`api.getDeck(id)` etc.) and show three states: loading (`.skel` blocks), error (the `ApiError`
  message in plain words, plus a retry button), and data. Route params: `useParams()` from `next/navigation`.
- Colours, fonts, radii and motion come **only** from `web/src/styles/tokens.css` variables (`var(--surface)` etc.). Global classes:
  `.page`, `.page-wide`, `.mono`, `.muted`, `.skel`, `.visually-hidden` in `web/src/app/globals.css`.
- The top bar is `web/src/components/AppHeader.tsx` (already in the layout; don't add another).
- Card images: plain `<img>` with `loading="lazy"` and an `alt` of the card name (Scryfall URLs from `image_uris.normal`/`small`/`art_crop`).

## Shared files you must not edit

`web/package.json`, `web/pnpm-lock.yaml`, `web/next.config.ts`, `web/tsconfig.json`, `web/eslint.config.mjs`, `web/playwright.config.ts`,
`web/src/app/layout.tsx`, `web/src/app/globals.css`, `web/src/styles/**`, `web/src/api/**`, `web/src/components/AppHeader.*`,
`web/src/components/ui/**`, `web/mock/**`. If you need a change there, STOP and report it.

Shared UI pieces already exist in `web/src/components/ui/` (read them, reuse them): `ManaPips` (colour identity circles),
`BracketChip`, `Badge` (GC / COMBO / MLD / XT), `KeywordBadge` (two-letter keyword badge in the keyword's colour),
`Button`, `ErrorState`, and `useAsync(fn, key)` (loading/error/data hook; `key` is a string that changes when the request changes, e.g. `` `deck-${id}` ``). Import them from `@/components/ui`.

## The mock API

`web/mock/server.mjs` serves the API from `web/mock/data/*.json` (real analysis output of the Korvold sample deck). Read its header
comment: it lists which import URLs give which errors. Playwright starts it automatically on port 8100 and `next dev` on 3100
(see `web/playwright.config.ts`). To look at the app yourself: `pnpm mock` in one terminal (port 8000) and `pnpm dev` in another.

## Quality bar (from the mockup reviews)

- Meaning never depends on colour alone: pair colour with text or a two-letter badge.
- Every control is keyboard reachable with the visible focus ring (already global).
- Respect `prefers-reduced-motion` (already global).
- Works from 1440 px down to 375 px wide without horizontal page scroll (wide tables scroll inside their own box).
- No lorem ipsum, no invented numbers: every number shown comes from the API.
- Bracket and power are labelled as calculated by rules, not AI. No AI features in MVP1: leave out the mockups' "AI note",
  "Edit tags", "refined by AI" wording and the AI step text on Import.

## Acceptance (each web agent)

```
cd web
pnpm typecheck
pnpm lint
pnpm build
pnpm test:e2e tests/<your spec files>
```
