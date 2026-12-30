"""Regressions found on real decks after the first version was built."""

import pytest

from mtg_common.analysis_models import AnalyseRequest


@pytest.mark.parametrize("win_turn", ["by_4", "5_6", "7_8", "9_plus", None])
def test_every_win_turn_answer_is_accepted(win_turn):
    # YAML once read the unquoted enum values 5_6 and 7_8 as the integers 56 and 78,
    # so a real import with "Turns 7-8" failed analysis with a 422.
    req = AnalyseRequest.model_validate({
        "deck_version_id": 1,
        "cards": [],
        "intent": {"target_bracket": 2, "win_turn": win_turn, "is_cedh": False, "combo_timing": None},
        "settings": {"extra_turn_threshold": 2},
    })
    assert (req.intent.win_turn.value if req.intent.win_turn else None) == win_turn
