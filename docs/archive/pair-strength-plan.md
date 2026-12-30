> Exported from Claude artifact: https://claude.ai/artifact/UVCE1oNFE8s9CWzuqCmvgb
> Exported 2026-12-21. The artifact is kept; this copy is the version of record for Claude Code.

# Pair synergy strength plan

> **History.** Built in MVP3. How the score works now is in [analysis-engine.md](../analysis-engine.md).

Dec 11, 2026 · @Donovan

## The problem today

A synergy link exists whenever card X holds keyword a, card Y holds keyword b, and {a, b} is a relation in rules/keywords.yaml. Every link counts as 1, and a card's synergy score is simply how many distinct cards it links to, relative to the best-linked card (py/analysis/synergy.py). The backend ignores enabler/payoff roles; only the Graph lab works out arrow direction in the browser.

So Viscera Seer + Blood Artist (free, repeatable, output feeds input directly) scores the same as a one-shot token sorcery + an incidental sacrifice payoff.

## Proposal: a 0–100 strength per card pair

Each linked pair gets a strength from six factors.

| Factor | What it measures | Source |
| --- | --- | --- |
| Relation weight | How tight the keyword pair is in general: sac\_outlet + dies\_trigger is tight (3), equipment\_auras + evasion is loose (1) | New `weight: 1-3` on each of the 93 relations in rules/keywords.yaml |
| Role fit | One card enables and the other pays off, in the right direction (full), versus both enablers or both payoffs (half) | Rules, from existing tags; moves the Graph lab's direction logic into the backend |
| Repeatability | Does each card make or use the thing once (sorcery, ETB), each turn, or without limit (activated ability, every trigger) | AI, as a new per-tag field in the existing card pass; rule fallback when AI is off |
| Cost | Cheap cards and free activations score higher than expensive ones | Rules, from mana value and whether the activation needs mana |
| Stacking | Several relations between the same two cards add up, with diminishing returns | Rules |
| Combo | Both cards are in a Commander Spellbook combo matched in the deck | Existing combo data; pair is set to 100 and marked as a combo |

Rough formula: for each link, relation weight × role fit × repeatability of both cards × cost factor; links between the same pair are combined with diminishing returns, scaled to 0–100, and a combo pair is set to 100.

## Who assigns it: rules, with one AI field

Recommended: rules compute the score, and the AI only adds a per-card repeatability value (once / per turn / unlimited) to each tag it confirms or adds. That keeps AI cost per card (cached like today, one re-run when the prompt version goes to card-v2), keeps the score deterministic, and the user never has to check it.

Rejected: the AI rating every pair directly. A 100-card deck has thousands of linked pairs, results would vary run to run, and it would cost far more. If wanted later, the deep review could explain only the top 20 pairs.

Rule fallback for repeatability when AI is off: instants and sorceries are once; a `{cost}:` ability is unlimited; "at the beginning of" is per turn; ETB-only text is once.

## How the UI uses it

- Synergy graphs: link width and opacity follow strength; combo links get their own style; weak links (below about 25) are faint or hidden behind a "Show weak links" toggle.
- Card panel and Focus view: a "Best partners" list, the card's top 5 partners ranked by strength, each with a bar and a short why ("free sac outlet → repeatable death trigger").
- Focus graph: the first ring is ordered by strength.
- Keyword map: pair weight becomes the sum of strengths instead of the pair count.
- Card synergy score: based on its strongest partners instead of how many cards it links to.

## Contract changes

- SynergyEdge gains `strength` (0–100), `direction` (a\_to\_b, b\_to\_a or none) and an optional `combo_id`.
- Each analysed card gains `best_partners` (top 5 oracle ids with strength).
- Card pass output gains `repeat` per tag (once, per\_turn, unlimited). Generated Go and TypeScript types are refreshed.

## Build steps

1. Rules: add weights to all 93 relations (drafted by me for Donovan to approve, like the keyword list).
2. Analysis: strength, direction, best partners, new card score, unit tests.
3. LLM: repeat field in the card pass schema and prompt, prompt version card-v2.
4. Contracts and API: new fields through to the web.
5. Web: link width and opacity, weak-link toggle, Best partners list, Focus ordering.

Steps 1 and 3 can run in parallel; build agents use Haiku as before.

## Open choices for Donovan

1. Repeatability from the AI card pass with a rule fallback (recommended), or rules only.
2. Card synergy score from its strongest partners (recommended), or keep the link count and show strength separately.
3. Weak links faint by default (recommended), or hidden behind the toggle.
4. Combo pairs fixed at 100 (recommended), or a boost on top of the normal score.
5. Relation weights: I draft all 93 and you approve the list (recommended), or you set them.

## MVP3: check the relations against data

The 93 relations (and the 1–3 weights above) are hand-written judgment calls with no outside source. In MVP3, back each pair with data: how often the two keywords appear together across the cards of Commander Spellbook combos, and how often they co-occur in loaded decks. Pairs with little support get flagged for removal or a lower weight; strong keyword pairs missing from the list get proposed as new relations. Added at Donovan's ask on 2026-12-11.
