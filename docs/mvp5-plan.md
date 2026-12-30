# MVP5 plan: dev and live split, then accounts

Added 2026-12-26, updated 2026-12-28. Not built. What MVP4 taught us for this step is in its [post-mortem](archive/mvp4-post-mortem.md#lessons-for-mvp5).

**Decided (Donovan, 2026-12-28):** sign-up is by invite only, and people log in with a password, handled by Kratos. Donovan passes on invite and password reset links personally; the app sends no email. The Cloudflare login stays in front for the first few weeks after accounts launch, then Donovan decides whether to remove it. The dev and live split is part of this MVP. Later, live will move off Donovan's PC; that move is not part of MVP5, but nothing built here should depend on live running on it.

| # | Feature | Done when | Effort |
| --- | --- | --- | --- |
| 5.1 | A dev copy of the app, apart from live | One command starts it with its own database server, ports, logins and test data. `pnpm dev` and the scripts use it, and nothing in it can reach live data. Real AI is off unless switched on | M |
| 5.2 | Login system using [Ory Kratos](https://www.ory.sh/kratos/), self-hosted in the Docker stack | An invited person can sign up, log in, log out and recover an account. Signed-out visitors can't use the app or its API, and each user sees and edits only their own decks. | L |

What 5.1 involves, so that live can move later (detailed plan: [mvp5-dev-split-plan.md](mvp5-dev-split-plan.md)):

- **Settings** such as addresses, passwords and keys come from the environment, separately for dev and live.
- **Scripts** that read saved decks (`check-suggestions`, `tune-power`) use the dev copy unless told otherwise.
- **Live data** is only ever moved by backup and restore, which is also how the later move would work.

What 5.2 involves:

- **Kratos** runs as its own container, with its own schema and role in the existing Postgres. Its admin API is never published. An administrator can make a one-time recovery link or code there, with a time limit ([docs](https://www.ory.com/docs/kratos/manage-identities/account-recovery)). To try first: that this works without email set up, and that a new person can set their first password through it.
- **Web app** gets the login, sign-up, recovery and account screens. Kratos supplies the flows, not the pages.
- **Hub** checks the Kratos session on every request, on top of the existing host and origin checks in `guard.go`.
- **Decks** get an owner. Decks saved before this need to be assigned to your account.
- **Chats** become private to their owner. Today everyone can read every conversation.

- **AI use** is recorded per person: the token counts in `llm.usage` get an owner. The shared message limits stay as they are for now, with no per-person message limits.

**Later, after MVP5 (Donovan, 2026-12-28):** the message limits are removed. AI work is limited by token usage and context tracking instead. To settle then: the size of the budget, per person or shared, and how new, cached and output tokens count, since they cost different amounts.
