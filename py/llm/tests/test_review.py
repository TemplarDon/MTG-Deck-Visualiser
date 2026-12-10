"""Deck review tests with fakes. Owned by Q2. No network, no database."""

from __future__ import annotations

import pytest

from llm import config
from llm.review import run_review
from llm.tests.fakes import Call, FakeBudget, FakeClient, FakeRepo, make_cards, sample_analysis
from llm.types import LLMError

SETTINGS = config.load()
SUMMARY_HEADINGS = ["Game plan", "How the themes fit", "Key engines and combos", "Three weak spots"]
DEEP_HEADINGS = SUMMARY_HEADINGS + ["Cuts and adds toward your target bracket", "Mulligan and early turns"]
DECKLIST_HASH = "decklist-abc"


def _sections(headings: list[str]) -> dict:
    return {"sections": [{"heading": h, "body": f"Text for {h}."} for h in headings]}


def _payload(level: str) -> dict:
    return {"deck_version_id": 7, "decklist_hash": DECKLIST_HASH, "level": level,
            "deck_name": "Test Deck", "analysis": sample_analysis()}


def _run(payload, respond, *, repo=None, budget=None):
    repo = repo or FakeRepo(make_cards(0))
    client = FakeClient(respond)
    budget = budget or FakeBudget()
    result = run_review(payload, settings=SETTINGS, repo=repo, client=client, budget=budget, job_id=9)
    return result, repo, client, budget


def test_cached_review_is_returned_without_a_call():
    stored = {"level": "summary", "status": "ready", "sections": _sections(SUMMARY_HEADINGS)["sections"]}
    repo = FakeRepo(make_cards(0))
    repo.reviews[(DECKLIST_HASH, "summary", SETTINGS.review_prompt_version)] = stored
    result, _, client, budget = _run(_payload("summary"), lambda call: pytest.fail("must not call"), repo=repo)
    assert result == stored
    assert client.calls == []
    assert budget.checks == []


def test_summary_with_the_four_headings_in_order_is_saved():
    result, repo, client, budget = _run(_payload("summary"), lambda call: _sections(SUMMARY_HEADINGS))
    assert result == {"sections": 4}
    assert len(client.calls) == 1
    assert client.calls[0].model == SETTINGS.models["summary"]
    assert client.calls[0].max_output_tokens == 1500
    assert budget.checks == ["summary"]
    assert budget.records[0][0] == "summary"
    decklist_hash, level, version, model, sections = repo.saved_reviews[0]
    assert (decklist_hash, level, version, model) == (
        DECKLIST_HASH, "summary", SETTINGS.review_prompt_version, SETTINGS.models["summary"])
    assert [s["heading"] for s in sections] == SUMMARY_HEADINGS


def test_summary_sections_in_the_wrong_order_raise_llm_error():
    wrong = list(reversed(SUMMARY_HEADINGS))
    repo = FakeRepo(make_cards(0))
    with pytest.raises(LLMError):
        _run(_payload("summary"), lambda call: _sections(wrong), repo=repo)
    assert repo.saved_reviews == []


def test_summary_with_a_missing_heading_raises_llm_error():
    with pytest.raises(LLMError):
        _run(_payload("summary"), lambda call: _sections(SUMMARY_HEADINGS[:3]))


def test_deep_review_uses_the_deep_model_and_six_sections():
    result, repo, client, budget = _run(_payload("deep"), lambda call: _sections(DEEP_HEADINGS))
    assert result == {"sections": 6}
    call: Call = client.calls[0]
    assert call.model == SETTINGS.models["deep"]
    assert call.max_output_tokens == 4000
    assert budget.checks == ["deep"]
    assert budget.records[0][0] == "deep"
    _, level, _, _, sections = repo.saved_reviews[0]
    assert level == "deep"
    assert [s["heading"] for s in sections] == DEEP_HEADINGS


def test_deep_review_with_only_summary_sections_raises_llm_error():
    with pytest.raises(LLMError):
        _run(_payload("deep"), lambda call: _sections(SUMMARY_HEADINGS))


def test_review_user_message_is_built_from_the_analysis_only():
    _, _, client, _ = _run(_payload("summary"), lambda call: _sections(SUMMARY_HEADINGS))
    user = client.calls[0].user
    assert "6.5" in user                 # power score from the analysis input
    assert '"estimate":3' in user        # bracket estimate from the analysis input
    assert "Test Deck" in user


def test_budget_exceeded_stops_before_the_call():
    from llm.types import BudgetExceeded

    with pytest.raises(BudgetExceeded):
        _run(_payload("deep"), lambda call: pytest.fail("must not call"),
             budget=FakeBudget(exceed={"deep"}))
