"""The trial without a key or a real AI, on a test database (no saved decks needed: the Korvold fixture deck is used).
From the repository root:

  bash scripts/test-db.sh mtg_test_trial
  MSYS_NO_PATHCONV=1 docker run --rm --network mtg-deck-visualiser_default -v "$(pwd -W 2>/dev/null || pwd):/repo" \
    -w /repo/scripts/chat-trial -e TEST_DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_trial \
    python:3.12-slim sh -c "pip install -q -r requirements.txt -r ../../services/deck-analysis-service/requirements.txt \
    && python -m pytest -q -p no:cacheprovider test_trial.py"
"""

import asyncio
import json
import os
from pathlib import Path

import psycopg
import pytest

HERE = Path(__file__).resolve().parent
import data  # noqa: E402  (puts the app's packages on the path)
import agent as trial  # noqa: E402
import checks  # noqa: E402
import run as runner  # noqa: E402
from analysis.tests import test_service  # noqa: E402
from llm.agent import gate  # noqa: E402
from llm.agent.tools import TOOLS  # noqa: E402
from pydantic_ai import models  # noqa: E402
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart  # noqa: E402
from pydantic_ai.models.function import FunctionModel  # noqa: E402
from pydantic_ai.usage import RequestUsage  # noqa: E402

models.ALLOW_MODEL_REQUESTS = False
URL = os.environ.get("TEST_DATABASE_URL", "postgres://postgres:dev_postgres@127.0.0.1:5432/mtg_test_trial")
BY_NAME = {t.name: t for t in TOOLS}


@pytest.fixture(scope="module")
def deck():
    test_service.KORVOLD_DECK = data.ROOT / "fixtures" / "archidekt" / "deck-public.json"   # not mounted at /app here
    with psycopg.connect(URL) as writer:       # the rule tags the app builds at startup; the trial itself only reads
        data.service.ensure_tags(writer, data.rules_module.load())
    conn = psycopg.connect(URL, autocommit=True)
    return data.analysed("Korvold", test_service.korvold_request(4321), conn, lambda: psycopg.connect(URL))


def answer(text="Done.", cards=()):
    return json.dumps({"text": text, "cards": [{"name": n, "role": r, "reason": "It fits."} for n, r in cards]})


def fake(script):
    """A fake AI. script(call number, the last tool results) returns its answer (a string) or tool calls (a list)."""
    seen = []

    def reply(messages, info):
        results = [json.loads(p.content) for p in messages[-1].parts if isinstance(p, ToolReturnPart)]
        seen.append(repr(messages))
        turn = script(len(seen), results)
        if not info.function_tools and not isinstance(turn, str):
            turn = answer()
        parts = [TextPart(turn)] if isinstance(turn, str) else [ToolCallPart(n, a) for n, a in turn]
        return ModelResponse(parts=parts, usage=RequestUsage(input_tokens=1000, cache_read_tokens=200, output_tokens=100))
    return FunctionModel(reply, profile={"supports_json_schema_output": True}), seen


def call(deck, tool, **args):
    return json.loads(asyncio.run(gate.run_tool(trial.make_run(deck), BY_NAME[tool], args)))


def outside_name(deck):
    with deck.conn_factory() as conn:
        return conn.execute("SELECT name FROM card.cards WHERE legal_commander AND color_identity <@ '{B,R,G}'::text[] "
                            "AND name LIKE '%% %%' AND name NOT LIKE '%%//%%' AND NOT oracle_id = ANY(%s) ORDER BY name LIMIT 1",
                            (list(deck.in_deck),)).fetchone()[0]


# ---- the app's agent, with the analysis in this process -------------------------------------------------------

def test_a_tag_search_answer_says_where_its_card_came_from(deck):
    def script(n, results):
        if n == 1:
            return [("find_tags", {"words": "ramp"})]
        if n == 2:
            return [("search_cards", {"oracle_tags": [results[0]["tags"][0]["tag"]]})]
        return answer("Add it.", [(results[0]["cards"][0]["name"], "add")])
    model, _ = fake(script)
    r = trial.ask(model, deck, "Better ramp?")
    [card] = r["cards"]
    assert r["answer"] == "Add it." and [s["tool"] for s in r["steps"]] == ["find_tags", "search_cards"]
    assert card["found_by"] == "search" and card["search"]["oracle_tags"] and card["problem"] is None
    assert checks.tag_searched(card) and checks.check(r) == [] and len(r["tokens"]) == 3


def test_a_find_similar_card_counts_as_found_by_tags(deck):
    name = outside_name(deck)
    def script(n, results):
        if n == 1:
            return [("find_similar", {"card": name})]
        return answer("Add it.", [(results[0]["cards"][0]["name"], "add")])
    model, _ = fake(script)
    r = trial.ask(model, deck, "Cards like it?")
    if "error" in json.loads(r["steps"][0]["result"]):    # the small test DB may hold no card sharing its tags
        pytest.skip("no cards like it in the test database")
    [card] = r["cards"]
    assert card["search"]["like_card"] == name and checks.tag_searched(card) and checks.check(r) == []
    assert checks.evidence([r])["find_similar_calls"] == 1


def test_a_recalled_card_is_sent_back_and_counted(deck):
    name = outside_name(deck)
    model, seen = fake(lambda n, _: answer("Add it.", [(name, "add")]))
    r = trial.ask(model, deck, "Which cards do what it does?")
    assert len(seen) == 2 and r["sent_back"] and r["cards"][0]["problem"] == "not_found"
    assert any("came from no search" in line for line in checks.check(r))
    ev = checks.evidence([r])
    assert ev["not_found_sent_back"] == 1 and ev["not_found_left"] == 1 and ev["with_evidence"] == 0
    ok, why = checks.passed([r], {r["question"]})
    assert not ok and len(why) == 2
    unanswered = {**r, "answer": None}
    assert checks.passed([unanswered], set()) == (False, [f"No answer: {r['question']}"])


def test_each_tool_reaches_the_analysis_code(deck):
    assert call(deck, "find_tags", words="ramp")["tags"]
    assert "Close tags" in call(deck, "search_cards", oracle_tags=["land-rampp"])["message"]
    found = call(deck, "search_cards", job="ramp")
    assert found["cards"] and not {c["name"] for c in found["cards"]} & {c.name for c in deck.in_deck.values()}
    assert call(deck, "get_suggestions", kind="add")["gaps"] is not None
    tried = call(deck, "try_changes", add=[found["cards"][0]["name"]], cut=[])
    assert tried["after"]["total_cards"] == tried["before"]["total_cards"] + 1
    assert call(deck, "get_deck_report", section="bracket")["estimate"] == deck.analysis.bracket.estimate


def test_the_brief_is_the_apps(deck):
    text = trial.brief(deck)
    assert text.startswith("Deck name: Korvold") and "4321" not in text


def test_whole_run_and_page(deck):
    model, _ = fake(lambda n, _: answer("Cut **Sol Ring** <script>."))
    budget = trial.Budget(2)
    records = asyncio.run(runner.run([deck], {"gpt-6.2-sol": trial.Guarded(model, "gpt-6.2-sol", budget)}, budget))
    text = runner.page(records, budget)
    assert len(records) == 16 and len({r["question"] for r in records}) == 16 and all(r["answer"] for r in records)
    assert "<b>Sol Ring</b>" in text and "<script>" not in text and "Where cards came from" in text
    assert "Not passed" in text           # the questions about what cards do named no tag-searched cards
    assert all(r["cost"] for r in records) and budget.spent == pytest.approx(sum(r["cost"] for r in records))
    assert "Per answer" in text and "asked once" in text


def test_usage_and_how_alike_repeats_are(deck):
    model, _ = fake(lambda n, _: [("get_suggestions", {"kind": "add"})] if n == 1 else answer())
    budget = trial.Budget(2)
    records = asyncio.run(runner.run([deck], {"gpt-6.2-sol": trial.Guarded(model, "gpt-6.2-sol", budget)}, budget, only=1))
    assert checks.usage(records) == {"answers": 1, "tool_calls": 1.0, "ai_calls": 2.0, "input_tokens": 2000,
                                     "cached_tokens": 400, "output_tokens": 200}
    def said(question, *adds):
        return {"question": question, "answer": "x", "cards": [{"name": n, "role": "add"} for n in adds]
                + [{"name": "Cut Me", "role": "cut"}]}
    repeated = [said("Q1", "A", "B"), said("Q1", "A", "C"), said("Q1", "A"), said("Q2"), said("Q2"), said("Q3", "A"),
                {"question": "Q1", "answer": None, "cards": []}]
    assert checks.repeats(repeated) == {"Q1": 0.33, "Q2": 1.0}         # Q3 was asked once; a failed repeat is left out
    text = runner.page([{**records[0]}, {**records[0]}], budget)
    assert "1.00 over 1 questions" in text


# ---- spending ----------------------------------------------------------------------------------------------------

def test_budget_stops_before_the_call(deck):
    model, seen = fake(lambda n, _: answer())
    budget = trial.Budget(0.001)
    r = trial.ask(trial.Guarded(model, "gpt-6.2-sol", budget), deck, "hi")
    assert "Stopped before" in r["error"] and not seen and budget.spent == 0


def test_budget_counts_real_use_and_charges_failures_in_full(deck):
    model, _ = fake(lambda n, _: answer())
    budget = trial.Budget(2)
    trial.ask(trial.Guarded(model, "gpt-6.1-terra", budget), deck, "hi")
    assert budget.spent == pytest.approx((800 * 1 + 200 * 0.05 + 100 * 5) / 1e6) and budget.held == pytest.approx(0)

    def broken(*_):
        raise RuntimeError("provider down secret-key")
    before = budget.spent
    r = trial.ask(trial.Guarded(FunctionModel(broken), "gpt-6.1-terra", budget), deck, "hi", secret="secret-key")
    assert r["error"] and "secret-key" not in r["error"]
    assert budget.spent - before > 0.01 and budget.held == pytest.approx(0)


def test_budget_covers_all_runs_and_survives_a_crash(tmp_path):
    file = tmp_path / "spent.txt"
    first = trial.Budget(2, file=file)
    first.hold(0.5)
    first.settle(0.5, 0.2)
    first.hold(0.3)                      # then the script dies during a call
    second = trial.Budget(2, file=file)
    assert second.spent == pytest.approx(0.5)
    with pytest.raises(trial.BudgetStop):
        second.hold(1.6)


def test_budget_waits_for_running_calls():
    budget = trial.Budget(1.0)
    budget.hold(0.8)

    async def go():
        waiting = asyncio.create_task(budget.hold_when_free(0.5))
        await asyncio.sleep(0.05)
        assert not waiting.done()
        budget.settle(0.8, 0.1)
        await waiting
        with pytest.raises(trial.BudgetStop):
            budget.settle(0.5, 0.5)
            await budget.hold_when_free(0.5)
    asyncio.run(go())


def test_the_provider_puts_the_guard_around_each_model():
    budget = trial.Budget(1)
    provider = trial.openai_provider("gpt-6.2-sol", {"LLM_BASE_URL": "http://fake/", "LLM_API_KEY": "k"}, budget)

    async def go():
        async with provider.open(5, 100) as model:
            return model
    model = asyncio.run(go())
    assert isinstance(provider, trial.loop.Provider) and isinstance(model, trial.Guarded) and model.budget is budget
    with pytest.raises(SystemExit):
        trial.openai_provider("unpriced", {"LLM_BASE_URL": "x", "LLM_API_KEY": "k"}, budget)


def test_no_database_password_or_key_is_printed():
    for file in ("run.py", "agent.py", "data.py"):
        assert "print(env" not in (HERE / file).read_text(encoding="utf-8")
