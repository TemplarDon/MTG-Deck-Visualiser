> Exported from Claude artifact: https://claude.ai/artifact/P2ehngQsBjSQxZ7dvC3s1i
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# MVP3 and MVP4 plan

Dec 14, 2026

Ship the UI fixes first, then make stored analyses refresh correctly, then build MVP3. MVP4 starts after MVP3. This is a proposal from the [pair strength plan](https://claude.ai/artifact/UVCE1oNFE8s9CWzuqCmvgb) and `docs/tech-design.md`; nothing here is built.

Screens for the UI fixes and the user-facing parts of MVP3 and MVP4 are on the v5 page of the [mockup canvas](https://claude.ai/artifact/XhLhgeTHRxSCpebTUQrRzJ). Power tuning and keyword proposals are backend work with no screens.

## Before MVP3

| Step | What | Why first | Effort |
| --- | --- | --- | --- |
| 0a | UI fixes, P1 then P2, from the [UI/UX review](https://claude.ai/artifact/2dYWkm39xGSqpbFgVuAkfH) | MVP3 adds more to the same graphs | M |
| 0b | One analysis version, so weight and tag changes refresh saved decks | MVP3 tuning is invisible without it | S |
| 0c | Block other websites from calling the local API, and add backups | MVP4 adds paid chat calls | S |

## MVP3: better synergy and more ways in

Build in this order. Effort: S is about a day, M a few days, L a week or more. These are estimates.

| # | Feature | Done when | Effort |
| --- | --- | --- | --- |
| 3.1 | Synergy pair strength 0–100 with a short reason per link | Graphs show strength, and combos score 100 | L |
| 3.2 | Check the 93 keyword relations against combo and deck data | Weak pairs are pruned or re-weighted | M |
| 3.3 | Power tuning in the backend: a dry run compares before and after for every saved deck | Weights are tuned without any screen for the player | M |
| 3.4 | Import pasted text first, then other sites one at a time | A pasted list makes the same deck as a link | M |
| 3.5 | AI-proposed keywords, reviewed in the backend like a code change | The player never sees or approves keywords | M |

## MVP4: deck building help

Built and live since Dec 27, 2026, with changes. See the [post-mortem](mvp4-post-mortem.md).

| # | Feature | Done when | Effort |
| --- | --- | --- | --- |
| 4.1 | Card suggestions with a cut for each add. Code finds legal candidates and AI ranks them. | Every suggestion is legal, in colour and explained | L |
| 4.2 | Theory-crafting chat with read-only tools, including a what-if analysis | You apply a swap yourself as a new deck version | L |

MVP4 needs a card search endpoint, a second AI job lane and streaming replies. Check that your AI provider supports tool calling before building chat.

## MVP5: accounts

Added 2026-12-26. Not built.

| # | Feature | Done when | Effort |
| --- | --- | --- | --- |
| 5.1 | Login system using [Ory Kratos](https://www.ory.sh/kratos/), self-hosted in the Docker stack | You can sign up, log in, log out and recover an account. Signed-out visitors can't use the app or its API, and each user sees and edits only their own decks. | L |

What 5.1 involves:

- **Kratos** runs as its own container, with its own schema and role in the existing Postgres. Its admin API is never published.
- **Web app** gets the login, sign-up, recovery and account screens. Kratos supplies the flows, not the pages.
- **Hub** checks the Kratos session on every request, on top of the existing host and origin checks in `guard.go`.
- **Decks** get an owner. Decks saved before this need to be assigned to your account.

To decide before building: open sign-up or invite only, which login methods (password, email code, passkey, social), which email provider sends codes and recovery mail, and whether Cloudflare Access stays in front of the optional tunnel.

## Decisions for you

| Question | Recommendation |
| --- | --- |
| Do the UI fixes go before MVP3? | Yes |
| Which strength formula: the pair strength plan, or the tech design version that also discounts common keywords? | The plan, plus the common-keyword discount |
| Pasted text before site adapters? Moxfield has no open API that I know of. | Yes |
| Set a monthly AI spending cap when chat arrives? | Yes. You declined one for MVP2, so this is your call. |

## Left out

Deck version compare, tribal themes and "Edit tags" are not placed in MVP3 or MVP4.
