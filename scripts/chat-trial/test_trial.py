"""The trial without a database, a key or a real AI: python -m pytest test_trial.py"""

import asyncio
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import agent as trial  # noqa: E402
import checks  # noqa: E402
import data  # noqa: E402
import run as runner  # noqa: E402
from pydantic_ai import models  # noqa: E402
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart  # noqa: E402
from pydantic_ai.models.function import FunctionModel  # noqa: E402
from pydantic_ai.usage import RequestUsage  # noqa: E402

models.ALLOW_MODEL_REQUESTS = False
EXTRA = {"x1": ("Counterspell", ["U"], True), "x2": ("Black Market Connections", ["B"], True), "x3": ("Mana Crypt", [], False)}


@pytest.fixture(scope="module")
def deck():
    from analysis import bracket, power, strength, synergy, deck_themes, themes, rules as rm, deck as deck_mod
    from mtg_common.analysis_models import AnalysisSettings, DeckAnalysis, Intent
    os.environ["RULES_DIR"] = str(data.ROOT / "config" / "rules")
    pinned = rm.load(data.ROOT / "fixtures" / "rules" / "keywords-placeholder.yaml")
    from analysis.tests.fixture_deck import korvold_deck
    cards = korvold_deck(pinned)
    edges = strength.annotate(cards, synergy.edges(cards, pinned), pinned, [])
    links = synergy.link_counts(cards, edges)
    scores = synergy.scores(links, cards, edges)
    est = bracket.estimate(cards, [], Intent(target_bracket=2), AnalysisSettings(extra_turn_threshold=2))
    stats = deck_mod.stats(cards)
    a = DeckAnalysis(
        deck_version_id=987654, rules_version="t", data_version="t", computed_at=datetime.now(timezone.utc),
        keywords=[data.service.keyword_def(k) for k in pinned.keywords],
        cards=[data.service.analysed_card(c, links, scores, {}) for c in cards], stats=stats, edges=edges,
        keyword_map=synergy.keyword_map(cards, pinned), themes=themes.themes(cards, pinned),
        health=deck_mod.health(cards, stats), bracket=est,
        deck_themes=[{"name": "Sacrifice", "percent": 100, "points": 1, "card_count": 20}],
        power=power.score(cards, [], est.estimate, rm.load_power_weights()))
    index = data.CardIndex([(c.oracle_id, c.name) for c in cards] + [(i, n) for i, (n, _, _) in EXTRA.items()])
    d = data.Deck("Korvold", a, index)
    d.card_details = lambda ids: {i: {"name": index.names[i], "colour_identity": EXTRA[i][1] if i in EXTRA else ["B"],
                                      "legal_in_commander": EXTRA[i][2] if i in EXTRA else True, "text": "Text."} for i in ids}
    d.compare = lambda add, cut: (_ for _ in ()).throw(RuntimeError("no database"))
    return d


def scripted(*turns):
    """A fake AI that takes these turns in order and repeats the last one. Notes the tools and text it was given."""
    seen = []

    def reply(messages, info):
        seen.append(([t.name for t in info.function_tools], repr(messages) + repr(info)))
        turn = turns[min(len(seen), len(turns)) - 1]
        if not info.function_tools and not isinstance(turn, str):
            turn = "Final."
        parts = [TextPart(turn)] if isinstance(turn, str) else [ToolCallPart(n, a) for n, a in turn]
        return ModelResponse(parts=parts, usage=RequestUsage(input_tokens=1000, output_tokens=100))
    return FunctionModel(reply), seen


def ask(deck, model, question="hi"):
    return asyncio.run(trial.ask(model, deck, question))


def test_deck_number_never_reaches_the_ai(deck):
    model, seen = scripted([("get_deck_report", {"section": s}) for s in trial.SECTIONS], "Done.")
    r = ask(deck, model)
    assert r["answer"] == "Done." and len(r["steps"]) == len(trial.SECTIONS)
    assert not any('"error"' in s["result"] for s in r["steps"])
    assert "Korvold" in seen[0][1] and not any("987654" in text for _, text in seen)


def test_stops_at_the_call_limit_with_an_answer(deck):
    model, seen = scripted([("get_deck_report", {"section": "power"})])
    r = ask(deck, model)
    assert r["answer"] == "Final." and len(seen) == trial.AI_CALLS and seen[-1][0] == []


def test_too_many_tool_calls_at_once_are_refused(deck):
    model, seen = scripted([("get_deck_report", {"section": "mana"})] * 15, "Done.")
    r = ask(deck, model)
    assert r["answer"] == "Final." or r["answer"] == "Done."
    assert sum("limit_reached" in s["result"] for s in r["steps"]) == 5 and seen[1][0] == []


def test_names(deck):
    model, _ = scripted([("get_cards", {"names": ["viscera seer", "Mayhem Devill", "Counterspell"]})], "Done.")
    text = ask(deck, model)["steps"][0]["result"]
    assert '"did_you_mean":["Mayhem Devil"]' in text and '"in_deck":true' in text and '"fits_deck_colours":false' in text


@pytest.mark.parametrize("call,error", [
    ({"add": [], "cut": []}, "bad_input"), ({"add": ["Nope Nope"], "cut": []}, "not_found"),
    ({"add": ["Counterspell"], "cut": []}, "bad_input"), ({"add": ["Mana Crypt"], "cut": []}, "bad_input"),
    ({"add": [], "cut": ["Sol Ring"]}, "unavailable")])
def test_bad_changes(deck, call, error):
    model, _ = scripted([("try_changes", call)], "Done.")
    r = ask(deck, model)
    assert r["answer"] == "Done." and f'"error":"{error}"' in r["steps"][0]["result"]


def test_slow_tool_does_not_fail_the_message(deck, monkeypatch):
    monkeypatch.setattr(trial, "TOOL_SECONDS", 0.05)
    monkeypatch.setattr(trial, "report", lambda *_: time.sleep(0.3))
    model, _ = scripted([("get_deck_report", {"section": "mana"})], "Done.")
    r = ask(deck, model)
    assert r["answer"] == "Done." and "unavailable" in r["steps"][0]["result"]


def test_budget_stops_before_the_call(deck):
    model, seen = scripted("Done.")
    budget = trial.Budget(0.001)
    r = ask(deck, trial.Guarded(model, "gpt-6.2-sol", budget))
    assert "Stopped before" in r["error"] and not seen and budget.spent == 0


def test_budget_counts_real_use_and_charges_failures_in_full(deck):
    model, _ = scripted("Done.")
    budget = trial.Budget(2)
    ask(deck, trial.Guarded(model, "gpt-6.1-terra", budget))
    assert budget.spent == pytest.approx((1000 * 1 + 100 * 5) / 1e6) and budget.held == pytest.approx(0)

    def broken(*_):
        raise RuntimeError("provider down")
    before = budget.spent
    assert ask(deck, trial.Guarded(FunctionModel(broken), "gpt-6.1-terra", budget))["error"]
    assert budget.spent - before > 0.02 and budget.held == pytest.approx(0)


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


def test_cost_with_cache():
    use = SimpleNamespace(input_tokens=1000, cache_read_tokens=600, cache_write_tokens=300, output_tokens=10)
    assert trial.cost_of("gpt-6.1-terra", use) == pytest.approx((100 + 30 + 375 + 50) / 1e6)


def test_checks(deck):
    record = {"question": "q", "steps": [], "answer":
              "Keep Viscera Seer's outlet. Add **Counterspell**, Black Market Connections and Mana Crypt. Power goes to 47.3."}
    notes = " ".join(checks.check(deck, record, trial.brief(deck)))
    assert "Counterspell is outside" in notes and "Mana Crypt is not legal" in notes and "47.3" in notes
    assert "Black Market Connections was named without" in notes and "Viscera" not in notes


def test_shape_checks(deck):
    bad = {"question": "q", "steps": [], "answer": "# Plan\nThree swaps. **Big idea** first.\n- **Sol Ring**: makes mana.\nNothing was not saved. Let me know."}
    notes = " ".join(checks.check(deck, bad, trial.brief(deck)))
    for part in ("swaps", "heading", "Big idea", "closing", "without looking up the card text: Sol Ring"):
        assert part in notes
    good = {"question": "q", "answer": "Keep it. **Sol Ring** gives early mana.", "steps": []}
    assert checks.check(deck, good, trial.brief(deck)) == []


def test_whole_run_and_page(deck):
    model, _ = scripted([("get_deck_report", {"section": "health"})], "Cut **Sol Ring** <script>.")
    budget = trial.Budget(2)
    records = asyncio.run(runner.run([deck], {m: trial.Guarded(model, m, budget) for m in trial.PRICES}, budget))
    text = runner.page(records, budget)
    assert len(records) == 28 and len({r["question"] for r in records}) == 14 and all(r["answer"] for r in records)
    assert "<b>Sol Ring</b>" in text and "<script>" not in text


def test_no_database_password_or_key_is_printed():
    for file in ("run.py", "agent.py", "data.py"):
        assert "print(env" not in (HERE / file).read_text(encoding="utf-8")
