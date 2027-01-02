"""The names the app uses for jobs (ramp, removal and so on) and themes, from the same rules files as the Engine, and
each job's minimum where it has one."""

from __future__ import annotations

from dataclasses import dataclass, field

import yaml

from llm import config
from mtg_common.analysis_models import AnalysedCard, DeckAnalysis


@dataclass(frozen=True)
class Catalogue:
    jobs: dict[str, frozenset[str]]      # job id -> the keywords that do it
    themes: dict[str, frozenset[str]]    # theme name -> its keywords
    # job id -> (minimum, the keywords counted for it), for the jobs with a minimum: the health checks' in
    # thresholds.yaml and job_minimums in suggestions.yaml. card_advantage counts draw only, as the health check does.
    minimums: dict[str, tuple[int, frozenset[str]]] = field(default_factory=dict)

    def in_deck(self, job: str, analysis: DeckAnalysis) -> int:
        """How many commander and main cards that are not lands do the job, counted as the deck health checks count:
        a keyword in any role, a land by its front face."""
        keywords = self.minimums[job][1] if job in self.minimums else self.jobs[job]
        return sum(1 for c in analysis.cards if c.board.value != "maybe" and "Land" not in c.type_line.split(" // ")[0]
                   and keywords & {t.keyword for t in c.tags})

    def jobs_of(self, card: AnalysedCard) -> list[str]:
        does = {t.keyword for t in card.tags if t.role.value == "enabler"}
        return [job for job, keywords in self.jobs.items() if keywords & does]

    def theme_keywords(self, name: str, analysis: DeckAnalysis) -> frozenset[str] | None:
        """The keywords of a theme, or of one mechanic in this deck, by name. None when there is neither."""
        named = {t.lower(): k for t, k in self.themes.items()}
        mechanics = {k.name.lower(): frozenset((k.id,)) for k in analysis.keywords}
        wanted = name.strip().lower()
        return named.get(wanted) or mechanics.get(wanted)


def load() -> Catalogue:
    def read(name: str) -> dict:
        return yaml.safe_load((config.rules_dir() / name).read_text(encoding="utf-8"))
    suggestions, health = read("suggestions.yaml"), read("thresholds.yaml")["health"]
    jobs = {c["id"]: frozenset(c["keywords"]) for c in suggestions["categories"] if "keywords" in c}
    by_keyword = {k: health[f"{k}_min"] for k in ("ramp", "draw", "removal")} | suggestions.get("job_minimums", {})
    minimums = {}
    for job, keywords in jobs.items():
        if counted := frozenset(k for k in keywords if k in by_keyword):
            minimums[job] = (max(by_keyword[k] for k in counted), counted)
    return Catalogue(jobs=jobs, themes={t["name"]: frozenset(t["keywords"]) for t in read("themes.yaml")["themes"]},
                     minimums=minimums)
