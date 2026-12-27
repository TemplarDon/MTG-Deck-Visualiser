"""How a change of the deck is put into words, and how the notes read."""

from llm.agent.deck_change import MOST_NAMES, compare, describe
from llm.agent.memory import Memory


def state(cards, commanders=("K",), **figures):
    return {"cards": {n: [n, q] for n, q in cards.items()}, "commanders": list(commanders), "figures": {"cards": 100, "power": 5.0, **figures}}


def test_added_removed_and_copies():
    change = compare(state({"Forest": 10, "Old": 1, "Same": 1}), state({"Forest": 8, "New": 1, "Same": 1}, power=5.5))
    assert describe(change) == ("The deck's list was changed here. Everything before this was about the old list. "
                                "Added: New. Removed: 2x Forest, Old. Figures: power 5.0 to 5.5. Unchanged: cards 100.")


def test_no_change_and_the_first_question():
    assert compare(None, state({"A": 1})) is None
    assert compare(state({"A": 1}), state({"A": 1}, power=9.0)) is None


def test_another_commander_with_the_same_cards():
    change = compare(state({"A": 1, "B": 1}, ["A"]), state({"A": 1, "B": 1}, ["B"]))
    assert "Commander now: B." in describe(change)


def test_a_whole_new_list_is_cut_short():
    change = compare(state({"Old": 1}), state({f"Card {i:03}": 1 for i in range(90)}))
    assert f"and {90 - MOST_NAMES} more" in describe(change) and len(change["added"]) == 90


def test_empty_lists_are_left_out_of_the_notes():
    text = Memory(goals=["Win"], rules=["Under $5", "No tutors"], decisions=[], open_ideas=[], understanding=[]).as_text()
    assert text == "What the owner wants: Win\nThe owner's wishes and limits: Under $5 | No tutors"
