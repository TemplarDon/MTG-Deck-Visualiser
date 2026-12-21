"""Keyword proposals: the AI suggests up to three new synergy keywords for one decklist, and code checks them.

Nobody approves a proposal. The code accepts it only when every check passes, and stores the outcome of every
proposal in llm.tag_proposals. An accepted one goes to llm.ai_keywords, which analysis reads.
Patterns are Python regular expressions matched against the lower-cased oracle text of a card.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from llm.config import rules_dir
from llm.keywords import load_keywords
from llm.prompts import KEYWORD_TASK, keyword_message, keyword_schema
from llm.types import CardInput, LLMClient, LLMError, UsageLog

log = logging.getLogger("llm.keyword_proposals")

PROMPT_VERSION = "k2"
MAX_PROPOSALS = 3
MAX_CANDIDATE_TAGS = 60       # Oracle Tag slugs the prompt may offer
MIN_TAG_CARDS = 2             # a candidate tag must be held by at least this many deck cards
MAX_NAME = 40
MAX_PATTERN = 200
MAX_MATCHED = 1500            # commander-legal cards the patterns together may match
MAX_RELATIONS = 3
MIN_OVERLAP = 0.7             # Jaccard overlap of deck cards with an existing keyword -> merged
DEFAULT_WEIGHT = 2
ROLES = ("enabler", "payoff")
# A group with a repeat inside it that is repeated again, such as (a+)+ or (.*)*.
NESTED_QUANTIFIER = re.compile(r"\((?:[^()\\]|\\.)*[+*{](?:[^()\\]|\\.)*\)[+*{]")


class _Reject(Exception):
    """A check failed; the message is the reason after 'rejected: '."""


@dataclass
class _Context:
    deck: dict[str, CardInput]              # deck cards (basic lands and maybe-board left out) by oracle_id
    tagged: dict[str, set[str]]             # keyword id -> oracle_ids the analysis tags with it
    curated_ids: set[str]
    keyword_ids: list[str]                  # every existing keyword id, curated first
    names: list[tuple[str, str]]            # (id, name) of every existing keyword
    ai_cards: dict[str, set[str]]           # AI keyword id -> oracle_ids it names
    legal: list[tuple[str, str]]            # (oracle_id, lower-cased text) of commander-legal cards
    definitions: list[dict[str, str]] = field(default_factory=list)
    tags_by_card: dict[str, set[str]] = field(default_factory=dict)  # deck oracle_id -> Oracle Tag slugs
    known_tags: set[str] = field(default_factory=set)       # every slug in card.card_oracle_tags
    curated_tags: dict[str, str] = field(default_factory=dict)  # slug used by a curated keyword -> its id
    candidate_tags: list[str] = field(default_factory=list)     # slugs offered to the model


def request(payload: dict[str, Any], *, settings, repo) -> bool:
    """Queue the keyword proposals for this decklist unless they were asked for already. True when queued."""
    if not settings.enabled:
        return False
    body = {
        "deck_version_id": payload["deck_version_id"],
        "decklist_hash": payload["decklist_hash"],
        "deck_name": payload["deck_name"],
        "analysis": payload["analysis"],
        "prompt_version": PROMPT_VERSION,
    }
    return repo.enqueue_keyword_proposals(payload["deck_version_id"], body)


def run_keyword_proposals(payload: dict[str, Any], *, settings, repo, client: LLMClient, usage_log: UsageLog,
                          job_id: int | None) -> dict[str, int]:
    """Ask the model for proposals, check each one and store its outcome. Returns counts."""
    analysis, decklist_hash = payload["analysis"], payload["decklist_hash"]
    ctx = _context(analysis, repo)
    cards = [_card_message(ctx.deck[c["oracle_id"]], c, ctx)
             for c in _deck_cards(analysis) if c["oracle_id"] in ctx.deck]
    model = settings.models["summary"]
    result = client.chat_json(
        model=model,
        system=KEYWORD_TASK,
        user=keyword_message(payload["deck_name"], cards, ctx.definitions, ctx.candidate_tags),
        schema_name="keyword_proposals",
        schema=keyword_schema(),
    )
    usage_log.record("keywords", result.model, result.usage, job_id)
    raw = result.data.get("proposals") if isinstance(result.data, dict) else None
    if not isinstance(raw, list):
        raise LLMError("keyword answer has no proposals list")

    accepted = 0
    for index, item in enumerate(raw):
        proposal = item if isinstance(item, dict) else {}
        name = _text(proposal.get("name"))
        if index >= MAX_PROPOSALS:
            outcome, keyword = f"rejected: more than {MAX_PROPOSALS} proposals", None
        else:
            outcome, keyword = _check(proposal, ctx)
        dropped = _unknown_slugs(proposal, ctx)
        record = {**proposal, "dropped_oracle_tags": dropped} if dropped else proposal
        final = repo.save_keyword_proposal(decklist_hash, PROMPT_VERSION, result.model, name, record,
                                           outcome, keyword)
        if final == "accepted":
            accepted += 1
            log.info("keyword proposal %r accepted for decklist %s", name, decklist_hash)
    return {"proposals": len(raw), "accepted": accepted}


# ---- context and checks -----------------------------------------------------------------------------------------

def _deck_cards(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    """Analysis cards that are in the main deck: basic lands and the maybe board are left out."""
    return [c for c in analysis.get("cards") or []
            if isinstance(c, dict) and c.get("board") != "maybe" and "Basic" not in c.get("type_line", "")]


def _context(analysis: dict[str, Any], repo) -> _Context:
    deck_rows = _deck_cards(analysis)
    inputs = {c.oracle_id: c for c in repo.load_cards([c["oracle_id"] for c in deck_rows])}
    tagged: dict[str, set[str]] = {}
    for card in analysis.get("cards") or []:
        if not isinstance(card, dict):
            continue
        for tag in card.get("tags") or []:
            if isinstance(tag, dict) and isinstance(tag.get("keyword"), str):
                tagged.setdefault(tag["keyword"], set()).add(card["oracle_id"])
    curated = load_keywords(rules_dir())
    curated_tags = _curated_oracle_tags(rules_dir())
    tags_by_card = repo.oracle_tags_for(list(inputs))
    ai = repo.enabled_ai_keywords()
    ai_cards = {row["id"]: {c["oracle_id"] for c in row["cards"]
                            if isinstance(c, dict) and isinstance(c.get("oracle_id"), str)} for row in ai}
    definitions = [{"id": k.id, "name": k.name, "definition": k.definition} for k in curated]
    definitions += [{"id": r["id"], "name": r["name"], "definition": r["definition"]} for r in ai]
    return _Context(
        deck=inputs,
        tagged=tagged,
        curated_ids={k.id for k in curated},
        keyword_ids=[d["id"] for d in definitions],
        names=[(d["id"], d["name"]) for d in definitions],
        ai_cards=ai_cards,
        legal=repo.commander_oracle_texts(),
        definitions=definitions,
        tags_by_card={oid: tags_by_card.get(oid, set()) for oid in inputs},
        known_tags=repo.known_oracle_tag_slugs(),
        curated_tags=curated_tags,
        candidate_tags=_candidate_tags(tags_by_card, inputs, curated_tags),
    )


def _curated_oracle_tags(rules: Path) -> dict[str, str]:
    """Oracle Tag slug -> id of the curated keyword that uses it (oracle_tags or payoff_oracle_tags)."""
    data = yaml.safe_load((Path(rules) / "keywords.yaml").read_text(encoding="utf-8")) or {}
    out: dict[str, str] = {}
    for entry in data.get("keywords") or []:
        for slug in list(entry.get("oracle_tags") or []) + list(entry.get("payoff_oracle_tags") or []):
            out.setdefault(slug, entry["id"])
    return out


def _candidate_tags(tags_by_card: dict[str, set[str]], deck: dict[str, CardInput],
                    curated_tags: dict[str, str]) -> list[str]:
    """Oracle Tag slugs held by at least MIN_TAG_CARDS deck cards and used by no curated keyword, most common
    first (then by slug), at most MAX_CANDIDATE_TAGS."""
    counts: dict[str, int] = {}
    for oracle_id in deck:
        for slug in tags_by_card.get(oracle_id, set()):
            counts[slug] = counts.get(slug, 0) + 1
    shared = [(n, slug) for slug, n in counts.items() if n >= MIN_TAG_CARDS and slug not in curated_tags]
    return [slug for _, slug in sorted(shared, key=lambda x: (-x[0], x[1]))[:MAX_CANDIDATE_TAGS]]


def _unknown_slugs(proposal: dict[str, Any], ctx: _Context) -> list[str]:
    """Oracle Tag slugs in the proposal that are not in card.card_oracle_tags. They are dropped, not the proposal."""
    slugs = _text_list(proposal.get("enabler_oracle_tags")) + _text_list(proposal.get("payoff_oracle_tags"))
    return sorted({s for s in slugs if s not in ctx.known_tags})


def _check(proposal: dict[str, Any], ctx: _Context) -> tuple[str, dict[str, Any] | None]:
    """(outcome, keyword row to insert or None). The outcome is 'accepted', 'merged:<id>' or 'rejected: <reason>'."""
    try:
        return _check_proposal(proposal, ctx)
    except _Reject as e:
        return f"rejected: {e}", None


def _check_proposal(p: dict[str, Any], ctx: _Context) -> tuple[str, dict[str, Any] | None]:
    name = _text(p.get("name"))
    if not name or len(name) > MAX_NAME:
        raise _Reject(f"name must be 1 to {MAX_NAME} characters")
    slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
    if not slug:
        raise _Reject("name has no letters or digits")
    keyword_id = "ai_" + slug
    for existing_id, existing_name in ctx.names:
        if _key(name) in (_key(existing_name), _key(existing_id)):
            return f"merged:{existing_id}", None

    definition = _text(p.get("definition"))
    if not definition:
        raise _Reject("no definition")
    # Unknown slugs are dropped by _unknown_slugs; a slug a curated keyword uses means the idea is covered.
    enabler_tags = [s for s in _text_list(p.get("enabler_oracle_tags")) if s in ctx.known_tags]
    payoff_tags = [s for s in _text_list(p.get("payoff_oracle_tags")) if s in ctx.known_tags]
    for slug in enabler_tags + payoff_tags:
        if slug in ctx.curated_tags:
            raise _Reject(f"duplicate of curated keyword {ctx.curated_tags[slug]}")
    enabler_patterns = _patterns(p.get("enabler_patterns"))
    payoff_patterns = _patterns(p.get("payoff_patterns"))
    enabler_rx = [re.compile(x) for x in enabler_patterns]
    payoff_rx = [re.compile(x) for x in payoff_patterns]

    matched_legal = sum(1 for _, text in ctx.legal
                        if any(rx.search(text) for rx in enabler_rx + payoff_rx))
    if matched_legal > MAX_MATCHED:
        raise _Reject("too broad")

    # Deck cards the patterns match, with the roles they match.
    matched: dict[str, set[str]] = {}
    for oracle_id, card in ctx.deck.items():
        text = card.oracle_text.lower()
        held = ctx.tags_by_card.get(oracle_id, set())
        if any(rx.search(text) for rx in enabler_rx) or held & set(enabler_tags):
            matched.setdefault(oracle_id, set()).add("enabler")
        if any(rx.search(text) for rx in payoff_rx) or held & set(payoff_tags):
            matched.setdefault(oracle_id, set()).add("payoff")

    # Deck cards the model named (unknown ids and bad roles are ignored).
    named: list[tuple[str, str]] = []
    for c in p.get("cards") if isinstance(p.get("cards"), list) else []:
        if isinstance(c, dict) and isinstance(c.get("oracle_id"), str) and c["oracle_id"] in ctx.deck \
                and c.get("role") in ROLES:
            pair = (c["oracle_id"], c["role"])
            if pair not in named:
                named.append(pair)

    pairs = set(named) | {(oid, role) for oid, roles in matched.items() for role in roles}
    deck_ids = {oid for oid, _ in pairs}
    if len(deck_ids) < 2 or {role for _, role in pairs} != set(ROLES):
        raise _Reject("too few cards: needs two deck cards, with an enabler and a payoff")

    for existing_id in ctx.keyword_ids:
        theirs = (ctx.tagged.get(existing_id, set()) | ctx.ai_cards.get(existing_id, set())) & set(ctx.deck)
        union = deck_ids | theirs
        if union and len(deck_ids & theirs) / len(union) >= MIN_OVERLAP:
            return f"merged:{existing_id}", None

    row = {
        "id": keyword_id,
        "name": name,
        "definition": definition,
        "enabler_description": _text(p.get("enabler_description")),
        "payoff_description": _text(p.get("payoff_description")),
        "enabler_patterns": enabler_patterns,
        "payoff_patterns": payoff_patterns,
        "enabler_oracle_tags": enabler_tags,
        "payoff_oracle_tags": payoff_tags,
        "cards": [{"oracle_id": oid, "role": role} for oid, role in named],
        "relations": _relations(p.get("relations"), ctx.curated_ids),
    }
    return "accepted", row


def _patterns(value: Any) -> list[str]:
    """The patterns as text, each compiled, short and without a nested repeat. Otherwise _Reject. Missing is none."""
    if value is None:
        return []
    if not isinstance(value, list):
        raise _Reject("patterns are not a list")
    out = []
    for pattern in value:
        if not isinstance(pattern, str):
            raise _Reject("bad pattern: not text")
        if len(pattern) > MAX_PATTERN:
            raise _Reject(f"bad pattern: longer than {MAX_PATTERN} characters")
        if NESTED_QUANTIFIER.search(pattern):
            raise _Reject("bad pattern: nested repeat")
        try:
            re.compile(pattern)
        except Exception:
            raise _Reject("bad pattern: does not compile")
        out.append(pattern)
    return out


def _relations(value: Any, curated_ids: set[str]) -> list[dict[str, Any]]:
    """Links to existing curated keywords only, weight 1-3, at most three."""
    out: list[dict[str, Any]] = []
    for r in value if isinstance(value, list) else []:
        if not isinstance(r, dict) or not isinstance(r.get("keyword"), str) or r["keyword"] not in curated_ids:
            continue
        if any(x["keyword"] == r["keyword"] for x in out):
            continue
        weight = r.get("weight")
        if isinstance(weight, (int, float)) and not isinstance(weight, bool):
            weight = int(min(3, max(1, round(weight))))
        else:
            weight = DEFAULT_WEIGHT
        out.append({"keyword": r["keyword"], "weight": weight})
        if len(out) == MAX_RELATIONS:
            break
    return out


def _card_message(card: CardInput, analysis_card: dict[str, Any], ctx: _Context) -> dict[str, Any]:
    keywords = sorted({f"{t['keyword']} ({t['role']})" for t in analysis_card.get("tags") or []
                       if isinstance(t, dict) and "keyword" in t and "role" in t})
    offered = set(ctx.candidate_tags)
    slugs = sorted(ctx.tags_by_card.get(card.oracle_id, set()) & offered)
    return {"oracle_id": card.oracle_id, "name": card.name, "type_line": card.type_line,
            "oracle_text": card.oracle_text, "keywords": keywords, "oracle_tags": slugs}


def _text(value: Any) -> str:
    return value.strip() if isinstance(value, str) else ""


def _text_list(value: Any) -> list[str]:
    """The text items of a list, stripped, without repeats and in order. Anything else gives []."""
    if not isinstance(value, list):
        return []
    out: list[str] = []
    for item in value:
        s = _text(item)
        if s and s not in out:
            out.append(s)
    return out


def _key(text: str) -> str:
    """Letters and digits only, lower case, a plural 's' dropped: 'Sac outlets' and 'sac_outlet' compare equal."""
    s = re.sub(r"[^a-z0-9]", "", text.lower())
    return s[:-1] if len(s) > 1 and s.endswith("s") else s
