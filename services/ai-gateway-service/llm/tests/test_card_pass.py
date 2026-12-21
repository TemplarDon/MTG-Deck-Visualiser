"""Card pass tests with fakes. Owned by Q2. No network, no database.

The CardAITags check imports the generated model from mtg_common.analysis_models, where it lives (the brief named
mtg_common.llm_models, which has no CardAITags).
"""

from __future__ import annotations

import pytest
from mtg_common.analysis_models import CardAITags

from llm import config
from llm.card_pass import run_card_pass
from llm.config import rules_dir
from llm.keywords import load_keywords
from llm.tests.fakes import FakeUsageLog, FakeClient, FakeRepo, card_ids, card_responder, make_cards

SETTINGS = config.load()
CARD_MODEL = SETTINGS.models["card"]
ESCALATION_MODEL = SETTINGS.models["escalation"]


def _keyword_roles() -> dict[str, tuple[str, ...]]:
    return {k.id: k.roles for k in load_keywords(rules_dir())}


def _one_role_keyword(role: str) -> str:
    """A keyword the AI may use only with `role`."""
    return next(k for k, roles in _keyword_roles().items() if roles == (role,))


def _any_keyword_with(role: str) -> str:
    return next(k for k, roles in _keyword_roles().items() if role in roles)


def _run(cards, respond, *, current=None, ids=None, ai_keywords=None, payload=None):
    repo = FakeRepo(cards, current, ai_keywords)
    client = FakeClient(respond)
    usage_log = FakeUsageLog()
    result = run_card_pass({"oracle_ids": ids or [c.oracle_id for c in cards], **(payload or {})},
                           settings=SETTINGS, repo=repo,
                           client=client, usage_log=usage_log, job_id=5)
    return result, repo, client, usage_log


def _answer(oracle_id, **fields):
    base = {"oracle_id": oracle_id, "confirm": [], "remove": [], "add": [], "note": "A card.", "confidence": "high"}
    base.update(fields)
    return base


def test_sixty_cards_in_batches_of_25_make_three_calls():
    cards = make_cards(60)
    result, repo, client, usage_log = _run(cards, card_responder())
    assert [len(card_ids(c.user)) for c in client.calls] == [25, 25, 10]
    assert all(c.model == CARD_MODEL for c in client.calls)
    assert result == {"checked": 60, "saved": 60, "escalated": 0, "skipped": 0}
    assert len(repo.saved_cards) == 60


def test_cards_with_a_current_result_are_not_sent():
    cards = make_cards(60)
    current = {c.oracle_id: c.oracle_text_hash for c in cards[:10]}
    result, repo, client, _ = _run(cards, card_responder(), current=current)
    sent = [i for c in client.calls for i in card_ids(c.user)]
    assert sent == [c.oracle_id for c in cards[10:]]
    assert result["checked"] == 50


def test_a_stored_result_with_another_hash_is_sent_again():
    cards = make_cards(2)
    current = {cards[0].oracle_id: "an-old-hash"}
    _, _, client, _ = _run(cards, card_responder(), current=current)
    assert [i for c in client.calls for i in card_ids(c.user)] == [c.oracle_id for c in cards]


def test_no_cards_to_check_makes_no_call():
    cards = make_cards(3)
    current = {c.oracle_id: c.oracle_text_hash for c in cards}
    result, _, client, usage_log = _run(cards, card_responder(), current=current)
    assert client.calls == []
    assert result == {"checked": 0, "saved": 0, "escalated": 0, "skipped": 0}


def test_unknown_keyword_is_escalated_and_the_escalation_answer_is_saved():
    cards = make_cards(3)
    bad = _answer("card-001", add=[{"keyword": "not_a_keyword", "role": "enabler", "reason": "Nope."}])
    respond = card_responder({(CARD_MODEL, "card-001"): bad})
    result, repo, client, usage_log = _run(cards, respond)
    assert result == {"checked": 3, "saved": 3, "escalated": 1, "skipped": 0}
    assert [c.model for c in client.calls] == [CARD_MODEL, ESCALATION_MODEL]
    assert card_ids(client.calls[1].user) == ["card-001"]
    saved = {r["oracle_id"]: m for r, _, m in repo.saved_cards}
    assert saved["card-001"] == ESCALATION_MODEL


def test_wrong_role_is_escalated():
    cards = make_cards(1)
    keyword = _one_role_keyword("enabler")          # the AI may not give this keyword as a payoff
    bad = _answer("card-000", add=[{"keyword": keyword, "role": "payoff", "reason": "Wrong role."}])
    respond = card_responder({(CARD_MODEL, "card-000"): bad})
    result, repo, client, _ = _run(cards, respond)
    assert result["escalated"] == 1
    assert len(client.calls) == 2
    assert repo.saved_cards[0][0]["add"] == []      # the plain escalation answer, saved
    assert repo.saved_cards[0][2] == ESCALATION_MODEL


def test_remove_must_be_in_the_baseline():
    baseline = [{"keyword": "draw", "role": "enabler", "source": "regex"}]
    cards = make_cards(1, baseline=baseline)
    bad = _answer("card-000", remove=["removal"])   # not in the baseline
    respond = card_responder({(CARD_MODEL, "card-000"): bad})
    result, repo, _, _ = _run(cards, respond)
    assert result["escalated"] == 1
    assert repo.saved_cards[0][0]["remove"] == []


def test_low_confidence_is_escalated_and_the_escalation_answer_is_saved():
    cards = make_cards(1)
    respond = card_responder({
        (CARD_MODEL, "card-000"): _answer("card-000", note="Cheap note.", confidence="low"),
        (ESCALATION_MODEL, "card-000"): _answer("card-000", note="Escalated note.", confidence="high"),
    })
    result, repo, client, usage_log = _run(cards, respond)
    assert result == {"checked": 1, "saved": 1, "escalated": 1, "skipped": 0}
    assert len(repo.saved_cards) == 1               # the cheap answer is not saved on its own
    saved, _, model = repo.saved_cards[0]
    assert saved["note"] == "Escalated note."
    assert model == ESCALATION_MODEL


def test_usage_is_recorded_once_per_call_with_its_purpose():
    cards = make_cards(1)
    respond = card_responder({(CARD_MODEL, "card-000"): _answer("card-000", confidence="low")})
    _, _, _, usage_log = _run(cards, respond)
    assert [(purpose, model) for purpose, model, _, _ in usage_log.records] == [
        ("card", CARD_MODEL),
        ("escalation", ESCALATION_MODEL),
    ]
    assert all(job_id == 5 for _, _, _, job_id in usage_log.records)
    assert all(usage.input_tokens == 1000 for _, _, usage, _ in usage_log.records)


def test_missing_card_is_escalated():
    cards = make_cards(2)
    respond = card_responder({(CARD_MODEL, "card-001"): None})     # left out of the cheap answer
    result, repo, client, _ = _run(cards, respond)
    assert result == {"checked": 2, "saved": 2, "escalated": 1, "skipped": 0}
    assert card_ids(client.calls[1].user) == ["card-001"]


def test_reason_is_trimmed_to_fifteen_words():
    cards = make_cards(1)
    keyword = _any_keyword_with("enabler")
    long_reason = " ".join(f"w{i}" for i in range(1, 21))          # twenty words
    respond = card_responder({(CARD_MODEL, "card-000"): _answer(
        "card-000", add=[{"keyword": keyword, "role": "enabler", "reason": long_reason}])})
    _, repo, _, _ = _run(cards, respond)
    reason = repo.saved_cards[0][0]["add"][0]["reason"]
    assert reason == " ".join(f"w{i}" for i in range(1, 16))


def test_saved_results_validate_as_card_ai_tags():
    cards = make_cards(3)
    respond = card_responder({
        (CARD_MODEL, "card-000"): _answer("card-000", confidence="low"),
        (CARD_MODEL, "card-001"): _answer("card-001", add=[{"keyword": "not_a_keyword", "role": "enabler",
                                                              "reason": "Nope."}]),
    })
    _, repo, _, _ = _run(cards, respond)
    assert len(repo.saved_cards) == 3
    for result, oracle_text_hash, model in repo.saved_cards:
        validated = CardAITags.model_validate(result)
        assert validated.prompt_version == SETTINGS.card_prompt_version
        assert validated.model == model
        assert oracle_text_hash.startswith("hash-")


def _ai_keyword_row(**fields):
    """An enabled AI keyword as DbRepo.enabled_ai_keywords returns it. Payoff only, unless fields say otherwise."""
    row = {"id": "ai_test_lifegain", "name": "Lifegain payoff", "definition": "Cards that reward gaining life.",
           "enabler_description": None, "payoff_description": "Rewards life gain.",
           "enabler_patterns": [], "payoff_patterns": ["whenever you gain life"], "enabler_oracle_tags": [],
           "payoff_oracle_tags": [], "cards": [], "relations": []}
    row.update(fields)
    return row


def test_a_forced_job_asks_a_card_that_has_a_current_answer_and_replaces_it():
    cards = make_cards(2)
    current = {c.oracle_id: c.oracle_text_hash for c in cards}
    result, repo, client, _ = _run(cards, card_responder(), current=current, payload={"force": True})
    assert [i for c in client.calls for i in card_ids(c.user)] == [c.oracle_id for c in cards]
    assert len(repo.saved_cards) == 2
    assert result == {"checked": 2, "saved": 2, "escalated": 0, "skipped": 0}


def test_a_normal_job_still_skips_a_card_with_a_current_answer():
    cards = make_cards(2)
    current = {c.oracle_id: c.oracle_text_hash for c in cards}
    _, _, client, _ = _run(cards, card_responder(), current=current, payload={"force": False})
    assert client.calls == []


def test_ai_keyword_is_offered_to_the_model_and_marked_ai_made():
    cards = make_cards(1)
    _, _, client, _ = _run(cards, card_responder(), ai_keywords=[_ai_keyword_row()])
    call = client.calls[0]
    assert "ai_test_lifegain: Lifegain payoff - Cards that reward gaining life. Payoff: Rewards life gain. "\
           "(payoff) [AI-made]" in call.system
    assert "ai_test_lifegain" in call.schema["properties"]["cards"]["items"]["properties"]["add"]["items"]["properties"]["keyword"]["enum"]
    assert call.system.count("[AI-made]") == 1


def test_an_ai_keyword_answer_is_stored_with_its_role():
    cards = make_cards(1)
    add = [{"keyword": "ai_test_lifegain", "role": "payoff", "reason": "Draws when you gain life."}]
    respond = card_responder({(CARD_MODEL, "card-000"): _answer("card-000", add=add)})
    _, repo, _, _ = _run(cards, respond, ai_keywords=[_ai_keyword_row()])
    (saved, _, _), = repo.saved_cards
    assert saved["add"] == add


def test_an_ai_keyword_with_a_curated_id_is_not_offered_twice():
    cards = make_cards(1)
    _, _, client, _ = _run(cards, card_responder(), ai_keywords=[_ai_keyword_row(id=_any_keyword_with("payoff"))])
    assert "[AI-made]" not in client.calls[0].system
