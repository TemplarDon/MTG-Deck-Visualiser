"""What one chat message is about. Made by our code from the hub's request; the AI can neither see nor change it."""

from __future__ import annotations

from dataclasses import dataclass

from mtg_common.analysis_models import Intent


@dataclass(frozen=True)
class Scope:
    message_id: int
    deck_id: int
    deck_version_id: int
    decklist_hash: str
    deck_name: str
    intent: Intent                     # target bracket and the owner's other answers
    extra_turn_threshold: int
    trial_add: tuple[str, ...] = ()    # oracle_ids on the owner's trial list
    trial_cut: tuple[str, ...] = ()
