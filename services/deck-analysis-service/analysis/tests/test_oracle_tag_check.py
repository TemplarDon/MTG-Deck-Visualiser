"""The check for trivia-looking oracle tags in no list of config/rules/oracle-tags.yaml. Pure: no database."""

from __future__ import annotations

from analysis import oracle_tag_check, oracle_tags, rules


def _tag(slug: str, description: str = "", cards: int = 10):
    return oracle_tags._Tag(slug, "", description, cards, frozenset(), frozenset())


def test_undecided_trivia_and_gone_entries_are_listed():
    config = rules.load_oracle_tag_rules()
    found = {t.slug: t for t in [
        _tag("land-ramp", "Lands that put lands onto the battlefield."),
        _tag("punny-name"),                                            # skipped by a pattern
        _tag("tutors-by-name", "Tutor other cards by their name."),    # kept
        _tag("hats-named-after-cats", "Cards named after cats.", 5),   # undecided: a hint, in no list
        _tag("silly-storyline-hats", "", 50),                          # undecided: a hint in the slug
    ]}
    report = oracle_tag_check.check(found, config)
    assert [t.slug for t in report.undecided] == ["silly-storyline-hats", "hats-named-after-cats"]
    assert "alliteration" in report.gone and "tutors-by-name" not in report.gone
    assert report.skipped == 1


def test_every_listed_slug_is_decided_once():
    config = rules.load_oracle_tag_rules()
    assert not set(config["skip"]) & set(config["keep"])
    assert all(not oracle_tags.skipped(s) for s in config["keep"]) and all(oracle_tags.skipped(s) for s in config["skip"])
