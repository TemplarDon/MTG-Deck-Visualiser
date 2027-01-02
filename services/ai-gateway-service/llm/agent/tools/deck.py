"""Tools about the deck itself: get_deck_cards, get_deck_report, get_card_role, get_suggestions, try_changes."""

from __future__ import annotations

from collections import Counter
from typing import Literal

from pydantic import Field

from llm.agent.gate import Inputs, Run, Tool, ToolError, ToolResult
from llm.agent.tools.cards import JOBS
from llm.agent.tools.common import health_checks, one_of, open_slots, resolve_all
from mtg_common.analysis_models import AnalysedCard, DeckMeasures, SuggestedCard

MAX_CHANGES = 40
COMBOS_READ = 10         # per added card


class GetDeckCards(Inputs):
    job: str | None = Field(None, description=f"What the card does: {JOBS}.")
    theme: str | None = Field(None, description="A theme or mechanic of the deck, by its name in the app.")
    card_type: str | None = Field(None, max_length=60, description="Words that must all be in the type line.")
    min_mana_value: float | None = Field(None, ge=0)
    max_mana_value: float | None = Field(None, ge=0)
    board: Literal["deck", "maybe"] = Field("deck", description="deck, or maybe for the maybeboard.")


def get_deck_cards(run: Run, inputs: GetDeckCards) -> ToolResult:
    job = one_of(inputs.job.replace(" ", "_"), list(run.catalogue.jobs), "job") if inputs.job else None
    theme = None
    if inputs.theme:
        theme = run.catalogue.theme_keywords(inputs.theme, run.analysis)
        if theme is None:
            names = ", ".join(t.name for t in run.analysis.deck_themes or [])
            raise ToolError("bad_input", f"No theme or mechanic is called that. The deck's themes: {names}.")

    def wanted(c: AnalysedCard) -> bool:
        words = (inputs.card_type or "").lower().split()
        return ((c.board.value == "maybe") == (inputs.board == "maybe")
                and (inputs.min_mana_value is None or c.cmc >= inputs.min_mana_value)
                and (inputs.max_mana_value is None or c.cmc <= inputs.max_mana_value)
                and all(w in c.type_line.lower() for w in words)
                and (theme is None or any(t.keyword in theme for t in c.tags))
                and (job is None or job in run.catalogue.jobs_of(c)))
    found = sorted((c for c in run.analysis.cards if wanted(c)), key=lambda c: (c.board.value != "commander", c.cmc, c.name))
    details = run.cards.details(c.oracle_id for c in found)
    return ToolResult(
        {"total": len(found), "cards": [{
            "name": c.name, "qty": c.qty, "mana_cost": c.mana_cost, "type": c.type_line,
            "text": details[c.oracle_id]["text"], "jobs": run.catalogue.jobs_of(c), "synergy": c.score}
            for c in found if c.oracle_id in details]},
        texts={c.oracle_id: c.name for c in found if c.oracle_id in details})


Section = Literal["bracket", "power", "synergy", "themes", "health", "mana", "combos", "ai_summary"]


class GetDeckReport(Inputs):
    section: Section


def synergy_average(run: Run) -> int:
    """The Deck page's synergy figure: the average score of the non-land cards."""
    spells = [c for c in run.in_deck.values() if c.group.value != "Land"]
    count = sum(c.qty for c in spells)
    return round(sum(c.score * c.qty for c in spells) / count) if count else 0


def get_deck_report(run: Run, inputs: GetDeckReport) -> ToolResult:
    data = _SECTIONS[inputs.section](run)
    if slots := open_slots(run.analysis.stats.total_cards):
        data = {"unfinished": f"{slots} slots are open, so these figures are for a part of a deck.", **data}
    return ToolResult(data)


def _names(run: Run, ids: list[str]) -> list[str]:
    return [run.index.names.get(i, "unknown card") for i in ids]


def _bracket(run: Run) -> dict:
    b = run.analysis.bracket
    return {"how": "The highest floor among the rules below sets the estimate.", "estimate": b.estimate,
            "name": b.estimate_name.value, "target": b.target, "over_by": b.over_by,
            "cards_over_target": _names(run, b.cards_to_cut),
            "rules": [{"rule": r.name, "value": r.value, "status": r.status.value, "lowest_bracket": r.floor,
                       "detail": r.detail, "cards": _names(run, r.oracle_ids)} for r in b.rules],
            "cannot_tell": b.unknowns}


def _power(run: Run) -> dict:
    p = run.analysis.power
    return {"how": "A weighted average of the parts, kept inside the range for the deck's bracket.", "score": p.score,
            "before_range": p.raw_score, "range": [p.band.min, p.band.max],
            "parts": [{"part": s.name, "score": s.value, "weight": s.weight, "driven_by": _names(run, s.drivers)}
                      for s in p.subscores]}


def _synergy(run: Run) -> dict:
    spells = sorted((c for c in run.in_deck.values() if c.group.value != "Land"), key=lambda c: (-c.score, c.name))

    def show(cards: list[AnalysedCard]) -> list[dict]:
        return [{"card": c.name, "score": c.score, "linked_cards": c.links} for c in cards]
    return {"how": "Each non-land card is scored on its 5 strongest partners, against the best card in the deck (100). "
                   "The deck's figure is the average, so weakly linked cards pull it down.",
            "deck_average": synergy_average(run), "highest": show(spells[:12]), "lowest": show(spells[12:][-15:]),
            "no_links": sum(1 for c in spells if not c.links)}


def _themes(run: Run) -> dict:
    a = run.analysis
    keyword = {k.id: k.name for k in a.keywords}
    return {"how": "Percentages show how the deck's theme cards divide.",
            "themes": [{"theme": t.name, "percent": t.percent, "cards": t.card_count} for t in a.deck_themes or []],
            "mechanics": [{"mechanic": keyword.get(k.keyword, k.keyword), "enablers": k.enabler_count,
                           "payoffs": k.payoff_count, "cards": _names(run, k.oracle_ids)[:20]}
                          for k in sorted(a.keyword_map.keywords, key=lambda k: -k.count)[:10]]}


def _health(run: Run) -> dict:
    a = run.analysis
    return {"checks": [{"check": h.label, "status": h.status.value, "message": h.message,
                        "cards": _names(run, h.oracle_ids)[:25]} for h in health_checks(a.health, a.stats.total_cards)]}


def _mana(run: Run) -> dict:
    s = run.analysis.stats
    return {"cards": s.total_cards, "lands": s.lands, "average_mana_value": s.avg_mana_value,
            "curve": {("7+" if c.mv == 7 else str(c.mv)): c.count for c in s.curve}, "coloured_symbols": s.pips.model_dump()}


def _combos(run: Run) -> dict:
    combos = run.analysis.bracket.combos
    return {"total": len(combos), "combos": [
        {"cards": _names(run, c.oracle_ids), "makes": c.produces, "mana": c.mana_needed,
         "steps": (c.description or "")[:400]} for c in combos[:10]]}


def _ai_summary(run: Run) -> dict:
    sections = run.summary()
    if not sections:
        raise ToolError("not_found", "No AI summary has been written for this version of the deck.")
    return {"how": "Written earlier by an AI from the app's figures. Check a claim before you repeat it.", "sections": sections}


_SECTIONS = {"bracket": _bracket, "power": _power, "synergy": _synergy, "themes": _themes, "health": _health,
             "mana": _mana, "combos": _combos, "ai_summary": _ai_summary}


class GetCardRole(Inputs):
    name: str = Field(description="A card in the deck.")


def get_card_role(run: Run, inputs: GetCardRole) -> ToolResult:
    [oracle_id] = resolve_all(run, [inputs.name])
    card = run.in_deck.get(oracle_id)
    if card is None:
        raise ToolError("not_found", f"{run.index.names[oracle_id]} is not in the deck.")
    keyword = {k.id: k.name for k in run.analysis.keywords}
    partners: dict[str, dict] = {}
    for e in run.analysis.edges:
        if oracle_id not in (e.a, e.b):
            continue
        other = e.b if e.a == oracle_id else e.a
        entry = partners.setdefault(other, {"strength": e.strength or 0, "combo": bool(e.combo), "through": []})
        pair = " and ".join(dict.fromkeys(keyword.get(k, k) for k in (e.keyword_a, e.keyword_b)))
        if pair not in entry["through"]:
            entry["through"].append(pair)
    best = sorted(partners.items(), key=lambda p: (-p[1]["strength"], run.index.names.get(p[0], "")))[:8]
    details = run.cards.details([oracle_id]).get(oracle_id, {})
    return ToolResult({
        "name": card.name, "qty": card.qty, "commander": card.board.value == "commander", "mana_cost": card.mana_cost,
        "type": card.type_line, "text": details.get("text", ""), "jobs": run.catalogue.jobs_of(card),
        "mechanics": [{"mechanic": keyword.get(t.keyword, t.keyword), "role": t.role.value} for t in card.tags],
        "synergy": card.score, "linked_cards": card.links,
        "best_partners": [{"card": run.index.names.get(i, "unknown card"), **p, "through": p["through"][:3]} for i, p in best],
        "ai_note": run.notes().get(oracle_id)}, texts={oracle_id: card.name} if details else {})


class GetSuggestions(Inputs):
    kind: Literal["add", "cut"]
    gap: str | None = Field(None, description="With add: the title of one gap from an earlier call, for all its cards.")
    category: str | None = Field(None, description=f"With add: one category, e.g. {JOBS}, creatures or lands.")


def _suggested(c: SuggestedCard) -> dict:
    return {"name": c.name, "mana_cost": c.mana_cost, "type": c.type_line, "supports_themes": c.themes,
            "game_changer": c.game_changer, "popularity_rank": c.edhrec_rank, "approx_price_usd": c.price_usd}


def get_suggestions(run: Run, inputs: GetSuggestions) -> ToolResult:
    if inputs.gap and inputs.category or inputs.kind == "cut" and (inputs.gap or inputs.category):
        raise ToolError("bad_input", "Give a gap or a category, not both, and only with add.")
    found = run.client.suggestions()
    if inputs.kind == "cut":
        return ToolResult({"cards": [{"name": c.name, "supports_themes": c.themes, "reason": c.reason} for c in found.cuts]})
    if inputs.gap:
        title = one_of(inputs.gap, [g.title for g in found.gaps], "gap")
        gap = next(g for g in found.gaps if g.title == title)
        return ToolResult({"gap": gap.title, "reason": gap.reason, "cards": [_suggested(c) for c in gap.cards]},
                          found=_ids(gap.cards))
    if inputs.category:
        wanted = one_of(inputs.category.replace(" ", "_"), [c.id for c in found.categories], "category")
        cards = [c for g in found.categories if g.id == wanted for c in g.cards]
        return ToolResult({"category": wanted, **_job_count(run, wanted), "cards": [_suggested(c) for c in cards]},
                          found=_ids(cards))
    gaps, categories = [g.cards[:5] for g in found.gaps], [c.cards[:3] for c in found.categories]
    return ToolResult({
        "gaps": [{"gap": g.title, "theme": g.theme, "reason": g.reason, "best_cards": [c.name for c in cards]}
                 for g, cards in zip(found.gaps, gaps, strict=True)],
        "categories": {c.id: {**_job_count(run, c.id), "best_cards": [card.name for card in cards]}
                       for c, cards in zip(found.categories, categories, strict=True)}},
        found=_ids([c for cards in gaps + categories for c in cards]))


def _job_count(run: Run, category: str) -> dict:
    """For a category that is a job: how many deck cards do it, and its minimum where there is one."""
    if category not in run.catalogue.jobs:
        return {}
    minimum = run.catalogue.minimums.get(category)
    return {"in_deck": run.catalogue.in_deck(category, run.analysis), **({"minimum": minimum[0]} if minimum else {})}


def _ids(cards: list[SuggestedCard]) -> dict[str, str]:
    return {c.oracle_id: c.name for c in cards}


class TryChanges(Inputs):
    add: list[str] = Field(description="Names of cards to add. May be empty.")
    cut: list[str] = Field(description="Names of deck cards to cut, repeated for each copy. May be empty.")


def _measures(m: DeckMeasures) -> dict:
    out = {**m.model_dump(mode="json", exclude={"health", "deck_themes"}),
           "health_problems": [h.message for h in health_checks(m.health, m.total_cards) if h.status.value != "pass"],
           "themes": {t.name: t.percent for t in m.deck_themes[:5]}}
    if slots := open_slots(m.total_cards):
        out["open_slots"] = slots
    return out


def try_changes(run: Run, inputs: TryChanges) -> ToolResult:
    if not 1 <= len(inputs.add) + len(inputs.cut) <= MAX_CHANGES:
        raise ToolError("bad_input", f"Give 1 to {MAX_CHANGES} cards.")
    ids = resolve_all(run, inputs.add + inputs.cut)
    add, cut = ids[:len(inputs.add)], ids[len(inputs.add):]
    details = run.cards.details(add)
    problems = []
    for i in dict.fromkeys(add):
        if i in run.in_deck:
            problems.append(f"{run.index.names[i]} is already in the deck")
        elif not details[i]["legal_in_commander"]:
            problems.append(f"{details[i]['name']} is not legal in Commander")
        elif run.fits_colours(details[i]["colour_identity"]) is False:
            problems.append(f"{details[i]['name']} is outside the deck's colours")
    problems += [f"{run.index.names[i]} can only be added once here" for i, n in Counter(add).items() if n > 1]
    for i, n in Counter(cut).items():
        held = run.in_deck.get(i)
        if held is None:
            problems.append(f"{run.index.names[i]} is not in the deck, so it can't be cut")
        elif i in run.commanders:
            problems.append(f"{held.name} is the commander and can't be cut")
        elif n > held.qty:
            problems.append(f"the deck has only {held.qty} of {held.name}")
    if problems:
        raise ToolError("bad_input", "Nothing was tried: " + "; ".join(problems) + ".")
    result = run.client.what_if(add, cut)
    names = {"add": [run.index.names[i] for i in add], "cut": [run.index.names[i] for i in cut]}
    data = {**names, "game_changers_added": [d["name"] for d in details.values() if d["game_changer"]],
            "target_bracket": run.scope.intent.target_bracket,
            "before": _measures(result.before), "after": _measures(result.after)}
    if result.after.combos > result.before.combos:
        data["combos_completed"] = _completed(run, add, cut)
    return ToolResult(data, changes={
        "add": [{"oracle_id": i, "name": run.index.names[i]} for i in add],
        "cut": [{"oracle_id": i, "name": run.index.names[i]} for i in cut], "before": result.before.model_dump(mode="json"), "after": result.after.model_dump(mode="json")})



def _completed(run: Run, add: list[str], cut: list[str]) -> list[dict]:
    """For each added card, the known combos it completes: how many, and one of them."""
    left = Counter({i: c.qty for i, c in run.in_deck.items()}) - Counter(cut)
    deck, out = [*left, *add], []
    for i in add:
        combos, _, _ = run.cards.combos([i], deck, run.commanders, None if run.colours is None else sorted(run.colours), COMBOS_READ)
        whole = [c for c in combos if not c["missing"]]
        if whole:
            others = [run.index.names[o] for o in whole[0]["cards"] if o != i]
            out.append({"card": run.index.names[i], "combos": f"{COMBOS_READ} or more" if len(whole) == COMBOS_READ else len(whole),
                        "for_example": {"with": others, "makes": whole[0]["produces"]}})
    return out


TOOLS = (
    Tool("get_deck_cards",
         "The deck's own cards with their full text, jobs and synergy score, by any mix of filters. Without filters the "
         "whole deck comes back, which is too long to fit, so filter.",
         GetDeckCards, get_deck_cards),
    Tool("get_deck_report",
         "One section of the app's report on this deck, with the reasons behind the figures.",
         GetDeckReport, get_deck_report),
    Tool("get_card_role",
         "What one card does in this deck: its text, jobs, mechanics, synergy score, best partners and any AI note.",
         GetCardRole, get_card_role),
    Tool("get_suggestions",
         "The app's own suggestions: gaps in the deck with cards that fill them, or cards to consider cutting with the "
         "reason. The lists are separate. For staples: each job category (ramp, removal and so on) says how many deck "
         "cards do it and the minimum where there is one. Card texts are not included.",
         GetSuggestions, get_suggestions),
    Tool("try_changes",
         "Bracket, power, synergy, health and themes of this deck before and after adding and cutting cards, by name, up "
         "to 40 in all. bracket_reasons says which rules raise the bracket, combos_completed which added cards complete known combos. Changes nothing in the saved deck.",
         TryChanges, try_changes),
)
