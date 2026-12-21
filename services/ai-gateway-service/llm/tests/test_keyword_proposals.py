"""Keyword proposals: checks on each proposal, the stored outcomes and the job queue. Owned by the keyword agent.

The checks run against an in-memory repo with three cards of known text, so the tests do not depend on the card
fixture. Queueing and the insert into llm.ai_keywords run against the test database.
"""

from __future__ import annotations

import dataclasses
import json
from typing import Any

import pytest

from llm import keyword_proposals
from llm.keyword_proposals import PROMPT_VERSION, request, run_keyword_proposals
from llm.store import DbRepo
from llm.tests.fakes import Call, FakeClient, FakeUsageLog
from llm.types import CardInput

HASH = "k" * 64


def _card(oracle_id: str, name: str, text: str, type_line: str = "Creature - Elf") -> CardInput:
    return CardInput(oracle_id=oracle_id, name=name, type_line=type_line, oracle_text=text,
                     oracle_text_hash=oracle_id, baseline=[])


CARDS = [
    _card("A", "Sac Altar", "Sacrifice a creature: Add {B}.", "Artifact"),
    _card("B", "Blood Pal", "Whenever another creature dies, you gain 1 life."),
    _card("C", "Quiet Elf", "Vigilance."),
]


# Oracle Tag slugs: two made-up ones (not curated) and one that the curated sac_outlet keyword uses.
TAGS = {"A": {"fake-enabler-tag", "sacrifice-outlet-creature"}, "B": {"fake-payoff-tag"}, "C": {"fake-enabler-tag"}}
KNOWN_TAGS = {"fake-enabler-tag", "fake-payoff-tag", "sacrifice-outlet-creature"}


class KeywordRepo:
    """The Repo methods the keyword logic uses, held in memory."""

    def __init__(self, cards=CARDS, legal=None, ai=None, tags=None, known=KNOWN_TAGS):
        self.cards = {c.oracle_id: c for c in cards}
        self.legal = list(legal or [])
        self.ai = list(ai or [])
        self.tags = dict(TAGS if tags is None else tags)
        self.known = set(known)
        self.saved: list[tuple[str, dict[str, Any], str, dict[str, Any] | None]] = []

    def load_cards(self, oracle_ids):
        return [self.cards[i] for i in oracle_ids if i in self.cards]

    def commander_oracle_texts(self):
        return self.legal

    def oracle_tags_for(self, oracle_ids):
        return {i: set(self.tags[i]) for i in oracle_ids if self.tags.get(i)}

    def known_oracle_tag_slugs(self):
        return set(self.known)

    def enabled_ai_keywords(self):
        return self.ai

    def save_keyword_proposal(self, decklist_hash, prompt_version, model, name, proposal, outcome, keyword):
        self.saved.append((name, proposal, outcome, keyword))
        return outcome


def _analysis(extra_tags: dict[str, list[str]] | None = None) -> dict[str, Any]:
    tags = extra_tags or {}
    return {
        "cards": [
            {"oracle_id": "A", "name": "Sac Altar", "board": "main", "type_line": "Artifact",
             "tags": [{"keyword": k, "role": "enabler", "source": "regex"} for k in tags.get("A", [])]},
            {"oracle_id": "B", "name": "Blood Pal", "board": "main", "type_line": "Creature - Elf",
             "tags": [{"keyword": k, "role": "payoff", "source": "regex"} for k in tags.get("B", [])]},
            {"oracle_id": "C", "name": "Quiet Elf", "board": "main", "type_line": "Creature - Elf", "tags": []},
            {"oracle_id": "F", "name": "Forest", "board": "main", "type_line": "Basic Land - Forest", "tags": []},
            {"oracle_id": "M", "name": "Maybe", "board": "maybe", "type_line": "Creature", "tags": []},
        ],
    }


def _good(**changes) -> dict[str, Any]:
    proposal = {
        "name": "Sacrifice engine",
        "definition": "Sacrifices a creature for value.",
        "enabler_description": "Sacrifice outlets.",
        "payoff_description": "Death triggers.",
        "enabler_patterns": [r"sacrifice a creature"],
        "payoff_patterns": [r"another creature dies"],
        "cards": [{"oracle_id": "A", "role": "enabler"}],
        "relations": [{"keyword": "dies_trigger", "weight": 5}, {"keyword": "not_a_keyword", "weight": 2}],
        "reason": "The altar feeds the death trigger.",
    }
    proposal.update(changes)
    return proposal


def _check(repo, *proposals):
    """Run the proposals through the job and return the saved outcomes, in order."""
    client = FakeClient(lambda call: {"proposals": list(proposals)})
    usage = FakeUsageLog()
    payload = {"deck_version_id": 1, "decklist_hash": HASH, "deck_name": "Deck", "analysis": _analysis()}
    run_keyword_proposals(payload, settings=_settings(), repo=repo, client=client, usage_log=usage, job_id=5)
    return [outcome for _, _, outcome, _ in repo.saved], client, usage


def _settings():
    from llm import config
    return dataclasses.replace(config.load(), api_key="test-key", base_url="http://fake")


# ---- accept and merge ------------------------------------------------------------------------------------------

def test_a_good_proposal_is_accepted_and_stored_with_its_cards_and_relations():
    repo = KeywordRepo()
    outcomes, _, _ = _check(repo, _good())

    assert outcomes == ["accepted"]
    _, _, _, keyword = repo.saved[0]
    assert keyword["id"] == "ai_sacrifice_engine"
    assert keyword["cards"] == [{"oracle_id": "A", "role": "enabler"}]
    assert keyword["relations"] == [{"keyword": "dies_trigger", "weight": 3}]   # weight clamped, unknown dropped


def test_a_proposal_with_the_name_of_a_curated_keyword_is_merged():
    outcomes, _, _ = _check(KeywordRepo(), _good(name="Sac outlets"))
    assert outcomes == ["merged:sac_outlet"]


def test_a_proposal_with_the_name_of_an_ai_keyword_is_merged():
    ai = [{"id": "ai_sacrifice_engine", "name": "Sacrifice engines", "definition": "x",
           "cards": [], "relations": [], "enabler_patterns": [], "payoff_patterns": []}]
    outcomes, _, _ = _check(KeywordRepo(ai=ai), _good(name="Sacrifice engine"))
    assert outcomes == ["merged:ai_sacrifice_engine"]


def test_a_proposal_on_the_same_deck_cards_as_an_existing_keyword_is_merged():
    # The analysis already tags A and B with dies_trigger, so the overlap with the new keyword is 2 of 2.
    repo = KeywordRepo()
    client = FakeClient(lambda call: {"proposals": [_good(name="Fresh idea")]})
    payload = {"deck_version_id": 1, "decklist_hash": HASH, "deck_name": "Deck",
               "analysis": _analysis({"A": ["dies_trigger"], "B": ["dies_trigger"]})}
    run_keyword_proposals(payload, settings=_settings(), repo=repo, client=client, usage_log=FakeUsageLog(), job_id=1)
    assert repo.saved[0][2] == "merged:dies_trigger"


# ---- rejections -------------------------------------------------------------------------------------------------

def test_a_pattern_that_matches_too_many_commander_cards_is_too_broad(monkeypatch):
    monkeypatch.setattr(keyword_proposals, "MAX_MATCHED", 1)
    repo = KeywordRepo(legal=[("x", "sacrifice a creature."), ("y", "sacrifice a creature again.")])
    outcomes, _, _ = _check(repo, _good())
    assert outcomes == ["rejected: too broad"]


@pytest.mark.parametrize("pattern, reason", [
    ("(sacrifice", "bad pattern: does not compile"),
    ("(a+)+", "bad pattern: nested repeat"),
    ("(.*)*x", "bad pattern: nested repeat"),
    ("x" * 201, "bad pattern: longer than 200 characters"),
])
def test_a_bad_pattern_is_rejected(pattern, reason):
    outcomes, _, _ = _check(KeywordRepo(), _good(enabler_patterns=[pattern]))
    assert outcomes == [f"rejected: {reason}"]


def test_a_proposal_with_too_few_deck_cards_is_rejected():
    # Only one deck card (A) can be an enabler; nothing matches the payoff pattern and no payoff is named.
    outcomes, _, _ = _check(KeywordRepo(), _good(payoff_patterns=["zzz no match"]))
    assert outcomes == ["rejected: too few cards: needs two deck cards, with an enabler and a payoff"]


def test_unknown_card_ids_and_bad_roles_are_ignored_when_counting_cards():
    proposal = _good(cards=[{"oracle_id": "NOPE", "role": "enabler"}, {"oracle_id": "A", "role": "boss"}],
                     payoff_patterns=["zzz no match"])
    outcomes, _, _ = _check(KeywordRepo(), proposal)
    assert outcomes == ["rejected: too few cards: needs two deck cards, with an enabler and a payoff"]


def test_a_proposal_grounded_only_in_oracle_tags_is_accepted_and_its_tags_are_stored():
    # No patterns and no named cards: the tags alone match A and C as enablers and B as the payoff.
    repo = KeywordRepo()
    outcomes, _, _ = _check(repo, _good(enabler_patterns=[], payoff_patterns=[], cards=[], relations=[],
                                        enabler_oracle_tags=["fake-enabler-tag"],
                                        payoff_oracle_tags=["fake-payoff-tag"]))

    assert outcomes == ["accepted"]
    keyword = repo.saved[0][3]
    assert keyword["enabler_oracle_tags"] == ["fake-enabler-tag"]
    assert keyword["payoff_oracle_tags"] == ["fake-payoff-tag"]
    assert keyword["cards"] == []


def test_grounding_tags_alone_do_not_make_a_proposal_when_no_deck_card_holds_them():
    repo = KeywordRepo()
    outcomes, _, _ = _check(repo, _good(enabler_patterns=[], payoff_patterns=[], cards=[], relations=[],
                                        enabler_oracle_tags=["fake-enabler-tag"],
                                        payoff_oracle_tags=["fake-other"]))
    # fake-other is not a known slug, so it is dropped and the payoff side is empty.
    assert outcomes == ["rejected: too few cards: needs two deck cards, with an enabler and a payoff"]


def test_an_unknown_oracle_tag_is_dropped_and_the_rest_of_the_proposal_stands():
    repo = KeywordRepo()
    outcomes, _, _ = _check(repo, _good(enabler_oracle_tags=["fake-enabler-tag", "made-up-slug"],
                                        payoff_oracle_tags=["fake-payoff-tag", "also-made-up"]))

    assert outcomes == ["accepted"]
    name, proposal, _, keyword = repo.saved[0]
    assert keyword["enabler_oracle_tags"] == ["fake-enabler-tag"]
    assert keyword["payoff_oracle_tags"] == ["fake-payoff-tag"]
    assert proposal["dropped_oracle_tags"] == ["also-made-up", "made-up-slug"]


def test_a_proposal_with_no_dropped_tags_records_no_dropped_list():
    repo = KeywordRepo()
    _check(repo, _good(enabler_oracle_tags=["fake-enabler-tag"], payoff_oracle_tags=["fake-payoff-tag"]))
    assert "dropped_oracle_tags" not in repo.saved[0][1]


def test_a_slug_a_curated_keyword_uses_rejects_the_proposal_as_a_duplicate():
    repo = KeywordRepo()
    outcomes, _, _ = _check(repo, _good(enabler_oracle_tags=["sacrifice-outlet-creature"],
                                        payoff_oracle_tags=["fake-payoff-tag"]))
    assert outcomes == ["rejected: duplicate of curated keyword sac_outlet"]
    assert repo.saved[0][3] is None


def test_a_curated_payoff_slug_also_rejects_the_proposal():
    # death-trigger is an oracle tag of a curated keyword, so it is covered whichever side a proposal puts it on.
    repo = KeywordRepo(known=KNOWN_TAGS | {"death-trigger"})
    outcomes, _, _ = _check(repo, _good(payoff_oracle_tags=["death-trigger"]))
    assert outcomes[0].startswith("rejected: duplicate of curated keyword ")


def test_the_prompt_offers_shared_uncurated_oracle_tags_and_each_cards_own_of_them():
    repo = KeywordRepo()
    _, client, _ = _check(repo, _good())
    message = json.loads(client.calls[0].user)

    # fake-enabler-tag is held by two deck cards and not curated; sacrifice-outlet-creature is curated; the
    # fake-payoff-tag is held by one card only.
    assert message["oracle_tags"] == ["fake-enabler-tag"]
    by_name = {c["name"]: c for c in message["deck_cards"]}
    assert by_name["Sac Altar"]["oracle_tags"] == ["fake-enabler-tag"]
    assert by_name["Quiet Elf"]["oracle_tags"] == ["fake-enabler-tag"]
    assert by_name["Blood Pal"]["oracle_tags"] == []


def test_the_candidate_oracle_tags_are_capped(monkeypatch):
    monkeypatch.setattr(keyword_proposals, "MAX_CANDIDATE_TAGS", 0)
    _, client, _ = _check(KeywordRepo(), _good())
    assert json.loads(client.calls[0].user)["oracle_tags"] == []


def test_the_schema_and_prompt_ask_for_oracle_tags_and_patterns_are_optional():
    from llm.prompts import KEYWORD_TASK, keyword_schema
    props = keyword_schema()["properties"]["proposals"]["items"]["properties"]
    assert props["enabler_oracle_tags"] == {"type": "array", "items": {"type": "string"}}
    assert props["payoff_oracle_tags"] == {"type": "array", "items": {"type": "string"}}
    assert "enabler_oracle_tags" in KEYWORD_TASK and "optional" in KEYWORD_TASK
    assert PROMPT_VERSION == "k2"


def test_every_proposal_gets_an_outcome_and_only_three_are_checked():
    proposals = [_good(name=f"Idea {i}") for i in range(4)] + ["not an object"]
    outcomes, _, _ = _check(KeywordRepo(), *proposals)
    assert len(outcomes) == 5
    assert outcomes[3] == "rejected: more than 3 proposals"
    assert outcomes[4] == "rejected: more than 3 proposals"


def test_a_non_object_proposal_is_rejected_without_a_crash():
    outcomes, _, _ = _check(KeywordRepo(), "junk")
    assert outcomes == ["rejected: name must be 1 to 40 characters"]


# ---- the call ---------------------------------------------------------------------------------------------------

def test_the_model_is_the_summary_model_and_usage_is_logged_as_keywords():
    repo = KeywordRepo()
    _, client, usage = _check(repo, _good())

    call: Call = client.calls[0]
    assert call.model == _settings().models["summary"]
    assert call.schema_name == "keyword_proposals"
    assert "regular expressions" in call.system and "lower-cased" in call.system
    assert usage.records[0][0] == "keywords"
    assert usage.records[0][3] == 5


def test_the_model_sees_deck_cards_and_existing_keywords_but_not_basics_or_maybe_cards():
    repo = KeywordRepo()
    _, client, _ = _check(repo, _good())
    user = client.calls[0].user
    assert "Sac Altar" in user and "Blood Pal" in user and "Quiet Elf" in user
    assert '"name":"Forest"' not in user and '"name":"Maybe"' not in user
    assert '"id":"sac_outlet"' in user


def test_an_empty_answer_stores_nothing():
    repo = KeywordRepo()
    outcomes, _, _ = _check(repo)
    assert outcomes == []


def test_an_answer_without_a_proposals_list_is_an_error_for_the_worker_to_retry():
    from llm.types import LLMError
    client = FakeClient(lambda call: {"nope": []})
    with pytest.raises(LLMError):
        run_keyword_proposals({"deck_version_id": 1, "decklist_hash": HASH, "deck_name": "D",
                               "analysis": _analysis()},
                              settings=_settings(), repo=KeywordRepo(), client=client,
                              usage_log=FakeUsageLog(), job_id=1)


# ---- queueing and storage (test database) ----------------------------------------------------------------------

def _payload(analysis=None):
    return {"deck_version_id": 7, "decklist_hash": HASH, "deck_name": "Deck", "analysis": analysis or _analysis()}


@pytest.fixture
def keyword_db(db):
    with db() as conn:
        conn.execute("TRUNCATE llm.tag_proposals, llm.ai_keywords RESTART IDENTITY")
    return db


def _job_rows(db):
    with db() as conn:
        return conn.execute("SELECT kind, status FROM llm.jobs WHERE kind = 'keywords' ORDER BY id").fetchall()


def test_the_job_is_queued_once_per_decklist_and_prompt_version(keyword_db, settings):
    repo = DbRepo(keyword_db)
    assert request(_payload(), settings=settings, repo=repo) is True
    assert request(_payload(), settings=settings, repo=repo) is False
    assert _job_rows(keyword_db) == [("keywords", "queued")]

    job = repo.claim_next()
    assert job.payload["prompt_version"] == PROMPT_VERSION
    repo.finish(job.id, "done")
    assert request(_payload(), settings=settings, repo=repo) is False


def test_a_failed_job_is_queued_again_only_after_ten_minutes(keyword_db, settings):
    repo = DbRepo(keyword_db)
    request(_payload(), settings=settings, repo=repo)
    job = repo.claim_next()
    repo.finish(job.id, "failed", "boom")
    assert request(_payload(), settings=settings, repo=repo) is False

    with keyword_db() as conn:
        conn.execute("UPDATE llm.jobs SET finished_at = now() - interval '11 minutes' WHERE id = %s", (job.id,))
    assert request(_payload(), settings=settings, repo=repo) is True


def test_request_does_nothing_when_ai_is_off(keyword_db, settings):
    off = dataclasses.replace(settings, api_key="", missing=["LLM_API_KEY"])
    assert request(_payload(), settings=off, repo=DbRepo(keyword_db)) is False
    assert _job_rows(keyword_db) == []


def test_an_accepted_keyword_stores_its_oracle_tags(keyword_db):
    repo = DbRepo(keyword_db)
    row = {"id": "ai_tagged", "name": "Tagged", "definition": "d", "enabler_description": "e",
           "payoff_description": "p", "enabler_patterns": [], "payoff_patterns": [],
           "enabler_oracle_tags": ["fake-enabler-tag"], "payoff_oracle_tags": ["fake-payoff-tag"],
           "cards": [], "relations": []}
    assert repo.save_keyword_proposal(HASH, PROMPT_VERSION, "m", "Tagged", {}, "accepted", row) == "accepted"

    with keyword_db() as conn:
        stored = conn.execute("SELECT enabler_oracle_tags, payoff_oracle_tags FROM llm.ai_keywords "
                              "WHERE id = 'ai_tagged'").fetchone()
    assert stored == (["fake-enabler-tag"], ["fake-payoff-tag"])


def test_an_accepted_keyword_is_inserted_once_and_a_second_is_merged(keyword_db, settings):
    repo = DbRepo(keyword_db)
    row = {"id": "ai_sacrifice_engine", "name": "Sacrifice engine", "definition": "d",
           "enabler_description": "e", "payoff_description": "p", "enabler_patterns": ["a"],
           "payoff_patterns": ["b"], "cards": [{"oracle_id": "A", "role": "enabler"}],
           "relations": [{"keyword": "dies_trigger", "weight": 2}]}
    assert repo.save_keyword_proposal(HASH, PROMPT_VERSION, "m", "Sacrifice engine", {}, "accepted", row) == "accepted"
    assert repo.save_keyword_proposal(HASH, PROMPT_VERSION, "m", "Sacrifice engine", {}, "accepted", row) \
        == "merged:ai_sacrifice_engine"

    with keyword_db() as conn:
        assert conn.execute("SELECT count(*) FROM llm.ai_keywords").fetchone()[0] == 1
        assert conn.execute("SELECT count(*) FROM llm.tag_proposals").fetchone()[0] == 2
    assert [k["id"] for k in repo.enabled_ai_keywords()] == ["ai_sacrifice_engine"]
