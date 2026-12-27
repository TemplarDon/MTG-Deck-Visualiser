"""The names the app uses for jobs (ramp, removal and so on) and themes, from the same rules files as the Engine."""

from __future__ import annotations

from dataclasses import dataclass

import yaml

from llm import config
from mtg_common.analysis_models import AnalysedCard, DeckAnalysis


@dataclass(frozen=True)
class Catalogue:
    jobs: dict[str, frozenset[str]]      # job id -> the keywords that do it
    themes: dict[str, frozenset[str]]    # theme name -> its keywords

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
    return Catalogue(
        jobs={c["id"]: frozenset(c["keywords"]) for c in read("suggestions.yaml")["categories"] if "keywords" in c},
        themes={t["name"]: frozenset(t["keywords"]) for t in read("themes.yaml")["themes"]},
    )
