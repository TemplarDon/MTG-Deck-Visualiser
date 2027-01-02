"""Load config/rules/keywords.yaml and config/rules/power-weights.yaml."""

from __future__ import annotations

import hashlib
import os
import re
from functools import lru_cache
from dataclasses import dataclass, field
from pathlib import Path

import yaml


DEFAULT_RELATION_WEIGHT = 2

# Bump when tagging.py changes what it writes, so every card is tagged again.
TAGGING_VERSION = "3"
# Bump when any other analysis code changes a result, so saved decks are analysed again.
ANALYSIS_CODE_VERSION = "10"

# Keyword and signal ids that power, health and the bracket look up by name.
REQUIRED_KEYWORDS = ("ramp", "draw", "removal", "wipe", "tutor", "recursion")
REQUIRED_SIGNALS = ("extra_turn", "mass_land_denial")


def rules_dir() -> Path:
    """RULES_DIR env (set by Compose to /app/rules), else the repo's config/rules/ folder."""
    env = os.environ.get("RULES_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[3] / "config" / "rules"


@dataclass
class KeywordRule:
    id: str
    name: str
    abbr: str
    color: str
    engine: bool
    definition: str
    enabler_patterns: list[re.Pattern]
    payoff_patterns: list[re.Pattern]
    oracle_tags: list[str]
    oracle_tag_role: str
    exclude_types: list[str]
    types: list[str] = field(default_factory=list)      # type-line words that give `types_role`
    enabler_description: str | None = None               # shown in the keyword info popup
    payoff_description: str | None = None
    types_role: str = "enabler"
    payoff_oracle_tags: list[str] = field(default_factory=list)  # Oracle Tags that always mean payoff
    group: str = ""                                      # heading for the UI, e.g. "Tokens"
    own_only: bool = False                               # the enabler patterns skip what another player makes or does
    ai_generated: bool = False                           # proposed by the AI (see ai_keywords.py)


@dataclass
class Signal:
    id: str
    patterns: list[re.Pattern]
    oracle_tags: list[str]


@dataclass
class Rules:
    version: str                                  # hash of keywords.yaml and TAGGING_VERSION
    keywords: list[KeywordRule]
    relations: list[tuple[str, str]]              # undirected keyword pairs
    signals: list[Signal]
    body: dict = field(repr=False)                # the parsed YAML, stored in analysis.mechanic_rules
    relation_weights: dict[frozenset[str], int] = field(default_factory=dict)  # 1-3 per relation
    # Keywords whose self-relation links only a payoff to an enabler (creature types, see typal.py).
    payoff_links: set[str] = field(default_factory=set)

    def relation_weight(self, a: str, b: str) -> int:
        """How tightly keywords a and b feed each other, 1-3 (DEFAULT_RELATION_WEIGHT when unset)."""
        return self.relation_weights.get(frozenset((a, b)), DEFAULT_RELATION_WEIGHT)

    def keyword(self, keyword_id: str) -> KeywordRule:
        for k in self.keywords:
            if k.id == keyword_id:
                return k
        raise KeyError(keyword_id)

    def keyword_ids(self) -> list[str]:
        return [k.id for k in self.keywords]

    def related(self, a: str, b: str) -> bool:
        return (a, b) in self.relations or (b, a) in self.relations


def load(path: Path | str | None = None) -> Rules:
    """Parse and validate keywords.yaml. Raises ValueError on a bad file."""
    p = Path(path) if path else rules_dir() / "keywords.yaml"
    raw = p.read_bytes()
    body = yaml.safe_load(raw)
    version = _digest(raw, TAGGING_VERSION.encode())
    kws: list[KeywordRule] = []
    for k in body["keywords"]:
        pats = k.get("patterns") or {}
        kws.append(KeywordRule(
            id=k["id"], name=k["name"], abbr=k["abbr"], color=k["color"], engine=bool(k.get("engine")),
            # `description` is the newer field name; `definition` is kept for older rules files.
            definition=k.get("description") or k.get("definition") or "",
            enabler_description=k.get("enabler_description"),
            payoff_description=k.get("payoff_description"),
            enabler_patterns=[re.compile(x) for x in pats.get("enabler") or []],
            payoff_patterns=[re.compile(x) for x in pats.get("payoff") or []],
            oracle_tags=list(k.get("oracle_tags") or []),
            oracle_tag_role=k.get("oracle_tag_role", "enabler"),
            exclude_types=list(k.get("exclude_types") or []),
            types=list(k.get("types") or []),
            types_role=k.get("types_role", "enabler"),
            payoff_oracle_tags=list(k.get("payoff_oracle_tags") or []),
            group=k.get("group", ""),
            own_only=bool(k.get("own_only")),
        ))
    ids = {k.id for k in kws}
    if len(ids) != len(kws):
        raise ValueError("duplicate keyword id in rules")
    relations = [(r["a"], r["b"]) for r in body.get("relations") or []]
    relation_weights: dict[frozenset[str], int] = {}
    for r in body.get("relations") or []:
        weight = int(r.get("weight", DEFAULT_RELATION_WEIGHT))
        if weight not in (1, 2, 3):
            raise ValueError(f"relation weight must be 1, 2 or 3: {r['a']}, {r['b']}")
        relation_weights[frozenset((r["a"], r["b"]))] = weight
    for a, b in relations:
        if a not in ids or b not in ids:
            raise ValueError(f"relation uses an unknown keyword: {a}, {b}")
    signals = [Signal(id=sid, patterns=[re.compile(x) for x in s.get("patterns") or []],
                      oracle_tags=list(s.get("oracle_tags") or []))
               for sid, s in (body.get("bracket_signals") or {}).items()]
    return Rules(version=version, keywords=kws, relations=relations, signals=signals, body=body,
                 relation_weights=relation_weights,
                 payoff_links={r["a"] for r in body.get("relations") or [] if r.get("payoff_only") and r["a"] == r["b"]})


def _digest(*parts: bytes) -> str:
    """First 12 hex chars of sha256 over the parts."""
    h = hashlib.sha256()
    for part in parts:
        h.update(part)
        h.update(b"\0")
    return h.hexdigest()[:12]


def check_required(rules: Rules) -> None:
    """Raise ValueError when a keyword or signal that scoring looks up by name is missing."""
    keywords, signals = set(rules.keyword_ids()), {s.id for s in rules.signals}
    missing = [k for k in REQUIRED_KEYWORDS if k not in keywords]
    missing += [s for s in REQUIRED_SIGNALS if s not in signals]
    if missing:
        raise ValueError("keywords.yaml lacks ids that scoring needs: " + ", ".join(missing))


@lru_cache(maxsize=None)
def load_thresholds() -> dict:
    """The parsed thresholds.yaml, read once per process. Callers must not change it."""
    return yaml.safe_load((rules_dir() / "thresholds.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def load_engine_rules() -> dict:
    """The parsed engine.yaml, read once per process. Callers must not change it."""
    return yaml.safe_load((rules_dir() / "engine.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def load_theme_rules() -> dict:
    """The parsed themes.yaml, read once per process. Callers must not change it."""
    return yaml.safe_load((rules_dir() / "themes.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def load_suggestion_rules() -> dict:
    """The parsed suggestions.yaml, read once per process. Callers must not change it."""
    return yaml.safe_load((rules_dir() / "suggestions.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def load_oracle_tag_rules() -> dict:
    """The parsed oracle-tags.yaml, read once per process. Callers must not change it."""
    return yaml.safe_load((rules_dir() / "oracle-tags.yaml").read_text(encoding="utf-8"))


@lru_cache(maxsize=None)
def analysis_version() -> str:
    """One version for what a stored analysis depends on, apart from the card data, the request and
    late AI answers: the rules files, the card prompt version and the code. Read once per process,
    like the rules themselves."""
    folder = rules_dir()
    files = ("keywords.yaml", "power-weights.yaml", "thresholds.yaml", "engine.yaml", "themes.yaml")
    llm = yaml.safe_load((folder / "llm.yaml").read_bytes())
    return _digest(
        *((folder / name).read_bytes() for name in files),
        llm["card_pass"]["prompt_version"].encode(),
        TAGGING_VERSION.encode(),
        ANALYSIS_CODE_VERSION.encode(),
    )


def load_power_weights(path: Path | str | None = None) -> dict:
    """The parsed power-weights.yaml as a dict: {weights, inputs, bands}. bands keys are ints 1-5."""
    p = Path(path) if path else rules_dir() / "power-weights.yaml"
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    data["bands"] = {int(k): v for k, v in data["bands"].items()}
    return data
