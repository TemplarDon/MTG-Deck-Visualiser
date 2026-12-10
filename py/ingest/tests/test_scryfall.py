"""Card name rules and row builders for Scryfall records. Hand-written records, no network."""

from ingest import scryfall


def _row(c: dict) -> dict:
    return dict(zip(scryfall.CARD_COLUMNS, scryfall.card_row(c)))


def test_card_name_rules():
    # Reversible printings repeat one name on both faces: the name is the face name, once.
    reversible = {
        "name": "X // X",
        "layout": "reversible_card",
        "oracle_id": "rev-1",
        "card_faces": [{"name": "X", "oracle_id": "rev-1"}, {"name": "X", "oracle_id": "rev-1"}],
    }
    assert scryfall.card_name(reversible) == "X"

    # Art-series, token and front_card records are never decklist cards, even with a real name.
    for layout in ("art_series", "token", "front_card"):
        record = {"name": "Lightning Bolt", "layout": layout, "oracle_id": f"{layout}-1"}
        assert not scryfall.is_deck_card(record), layout

    # A card whose oracle_id is only on its faces is kept, with that oracle_id.
    faces_only = {
        "name": "Delver of Secrets // Insectile Aberration",
        "layout": "transform",
        "card_faces": [
            {"name": "Delver of Secrets", "oracle_id": "delver-1"},
            {"name": "Insectile Aberration", "oracle_id": "delver-1"},
        ],
    }
    assert scryfall.is_deck_card(faces_only)
    assert scryfall.card_oracle_id(faces_only) == "delver-1"

    # Full name is exact; face names are fallbacks with is_exact = false.
    rows = scryfall.name_rows(faces_only)
    assert ("delver of secrets // insectile aberration", "delver-1", True) in rows
    assert ("delver of secrets", "delver-1", False) in rows
    assert ("insectile aberration", "delver-1", False) in rows
    assert all(not exact for _, _, exact in rows[1:])


def test_game_changer_and_legal_commander():
    sol_ring_like = {
        "name": "Sol Ring",
        "oracle_id": "gc-1",
        "layout": "normal",
        "type_line": "Artifact",
        "game_changer": True,
        "legalities": {"commander": "legal"},
    }
    row = _row(sol_ring_like)
    assert row["game_changer"] is True
    assert row["legal_commander"] is True

    not_legal = {**sol_ring_like, "game_changer": False, "legalities": {"commander": "banned"}}
    row = _row(not_legal)
    assert row["game_changer"] is False
    assert row["legal_commander"] is False


def test_printing_row_keeps_only_present_images():
    c = {
        "id": "p-1",
        "oracle_id": "o-1",
        "name": "Sol Ring",
        "set": "C21",
        "collector_number": "263",
        "lang": "en",
        "rarity": "uncommon",
        "released_at": "2021-04-23",
        "image_uris": {"small": "https://cards.scryfall.io/small/a.jpg", "normal": "https://cards.scryfall.io/normal/a.jpg"},
    }
    row = dict(zip(scryfall.PRINTING_COLUMNS, scryfall.printing_row(c)))
    assert row["set_code"] == "c21"
    assert row["released_at"] == "2021-04-23"
    assert sorted(row["image_uris"].obj) == ["normal", "small"]
