"""Shared helpers for the Python services. Owned by step 0; build agents use it but do not edit it.

- mtg_common.db: connect() and settings from the environment.
- mtg_common.analysis_models: Pydantic models generated from contracts/analysis.yaml (includes every
  shared schema from contracts/common.yaml, e.g. DeckAnalysis, Bracket, Power, FocusGraph, Tag).
- mtg_common.ingest_models: Pydantic models generated from contracts/ingest.yaml.

Regenerate the models with scripts/gen.sh; never edit them by hand.
"""
