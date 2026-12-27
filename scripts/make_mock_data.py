"""Build services/web-app/mock/data/*.json from a real analysis of the Korvold sample deck (fixtures/archidekt/deck-public.json).

Runs inside the analysis container against a test database loaded with fixtures:
  bash scripts/test-db.sh mtg_test_mock
  docker compose -f docker-compose.yml -f docker-compose.dev.yml run --rm --no-deps -v "$(pwd -W)/services/web-app/mock:/mock" \
    -e DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_mock analysis python /app/scripts_mock.py
(see scripts/make-mock-data.sh, which does exactly this)
"""

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from mtg_common.analysis_models import AnalyseRequest
from mtg_common.db import connect

from analysis import rules as rules_mod
from analysis import service

OUT = Path("/mock/data")
FIX = Path("/app/fixtures/archidekt/deck-public.json")


def main():
    deck = json.loads(FIX.read_text(encoding="utf-8"))
    cards = []
    for c in deck["cards"]:
        board = "commander" if any(x.lower() == "commander" for x in c["categories"]) else "main"
        cards.append({"oracle_id": c["card"]["oracleCard"]["uid"], "qty": c["quantity"], "board": board})
    # Make the sample show every bracket signal, like the v4 mockup: swap in a two-card combo
    # (Cauldron Familiar + Witch's Oven) and 4 Game Changers in the deck's colours, taking the slots from the
    # biggest basic-land row so the deck stays at 100. Two more cards go to the maybe-board.
    conn = connect()
    have = {c["oracle_id"] for c in cards}
    with conn.cursor() as cur:
        cur.execute("SELECT oracle_id FROM card.cards WHERE name IN ('Witch''s Oven', 'Cauldron Familiar')")
        combo = [r[0] for r in cur.fetchall() if r[0] not in have]
        cur.execute("SELECT oracle_id FROM card.cards WHERE game_changer AND color_identity <@ ARRAY['B','R','G'] "
                    "AND NOT (type_line LIKE '%%Land%%') ORDER BY name LIMIT 4")
        gcs_in = [r[0] for r in cur.fetchall() if r[0] not in have]
        cur.execute("SELECT oracle_id FROM card.cards WHERE name IN ('Mayhem Devil', 'Blood Artist')")
        maybe = [r[0] for r in cur.fetchall() if r[0] not in have]
        cur.execute("SELECT oracle_id FROM card.cards WHERE type_line LIKE 'Basic Land%%'")
        basics = {r[0] for r in cur.fetchall()}
    added = combo + gcs_in
    # Free one slot per added card: take from basic-land rows first, then drop the last plain main cards.
    need = len(added)
    for c in sorted((c for c in cards if c["oracle_id"] in basics), key=lambda c: -c["qty"]):
        while need and c["qty"] > 1:
            c["qty"] -= 1
            need -= 1
    while need:
        victim = next(c for c in reversed(cards) if c["board"] == "main" and c["oracle_id"] not in basics)
        cards.remove(victim)
        need -= 1
    cards += [{"oracle_id": o, "qty": 1, "board": "main"} for o in added]
    cards += [{"oracle_id": o, "qty": 1, "board": "maybe"} for o in maybe]
    r = rules_mod.load()
    w = rules_mod.load_power_weights()
    service.ensure_tags(conn, r)
    intent = {"target_bracket": 3, "win_turn": None, "is_cedh": None, "combo_timing": None}
    req = AnalyseRequest.model_validate({"deck_version_id": 1, "cards": cards, "intent": intent,
                                         "settings": {"extra_turn_threshold": 2}})
    analysis = service.analyse(conn, req, r, w).model_dump(mode="json")
    now = datetime.now(timezone.utc)
    iso = lambda d: d.isoformat().replace("+00:00", "Z")
    by_id = {c["oracle_id"]: c for c in analysis["cards"]}
    commanders = [c for c in analysis["cards"] if c["board"] == "commander"]
    cand = lambda c: {"oracle_id": c["oracle_id"], "name": c["name"], "type_line": c["type_line"], "image_uris": c.get("image_uris") or {}}

    detail = {
        "id": 1, "name": deck["name"], "source_site": "archidekt",
        "source_url": f"https://archidekt.com/decks/{deck['id']}", "version_id": 1, "intent": intent,
        "created_at": iso(now - timedelta(days=2)), "updated_at": iso(now - timedelta(days=2)), "stale": False,
        "analysis": analysis,
    }
    b, p = analysis["bracket"], analysis["power"]
    summary = {
        "id": 1, "name": deck["name"],
        "commanders": [{"oracle_id": c["oracle_id"], "name": c["name"], "image_uris": c.get("image_uris") or {}} for c in commanders],
        "color_identity": analysis["stats"]["color_identity"], "bracket": b["estimate"], "bracket_name": b["estimate_name"],
        "target_bracket": b["target"], "over_by": b["over_by"], "power": p["score"], "card_count": analysis["stats"]["total_cards"],
        "source_site": "archidekt", "source_url": detail["source_url"], "opened_at": iso(now - timedelta(hours=3)),
        "updated_at": detail["updated_at"],
    }
    second = {**summary, "id": 2, "name": "Korvold Budget Build", "bracket": 2, "bracket_name": "Core", "target_bracket": 2,
              "over_by": 0, "power": 4.4, "opened_at": iso(now - timedelta(days=3))}
    decks = {"decks": [summary, second], "pending_imports": [{
        "id": 7, "url": "https://archidekt.com/decks/1000002/tezzeret_artifacts", "status": "needs_input",
        "deck_name": "Tezzeret Artifacts", "commander_names": [], "reason": "Pick a commander", "created_at": iso(now - timedelta(days=1))}]}

    gcs = [c for c in analysis["cards"] if c["game_changer"] and c["board"] != "maybe"]
    preview = {
        "deck_name": deck["name"], "commanders": [cand(c) for c in commanders],
        "card_count": analysis["stats"]["total_cards"], "matched_count": len([c for c in cards if c["board"] != "maybe"]),
        "line_count": len([c for c in cards if c["board"] != "maybe"]), "maybe_count": 2,
        "color_identity": analysis["stats"]["color_identity"], "off_color_count": 0,
        "game_changers": [cand(c) for c in gcs],
        "two_card_combos": len([x for x in b["combos"] if x["card_count"] == 2]), "edh_bracket": None,
    }
    ready = {"id": 5, "url": detail["source_url"], "source": "archidekt", "status": "ready", "preview": preview,
             "deck_id": None, "created_at": iso(now)}
    legends = [c for c in analysis["cards"] if "Legendary Creature" in c["type_line"]][:4]
    needs = {**ready, "id": 6, "status": "needs_input",
             "preview": {**preview, "commanders": [], "color_identity": []},
             "pending_choices": {"needs_commander": True, "commander_candidates": [cand(c) for c in legends], "unresolved": []}}
    sources = {"sources": [
        {"id": "archidekt", "name": "Archidekt", "status": "supported", "hosts": ["archidekt.com", "www.archidekt.com"], "note": "Public and unlisted decks"},
        {"id": "moxfield", "name": "Moxfield", "status": "coming_later", "hosts": ["moxfield.com"], "note": "Coming later"},
        {"id": "tappedout", "name": "TappedOut", "status": "coming_later", "hosts": ["tappedout.net"], "note": "Coming later"},
        {"id": "deckstats", "name": "Deckstats", "status": "coming_later", "hosts": ["deckstats.net"], "note": "Coming later"},
        {"id": "mtggoldfish", "name": "MTGGoldfish", "status": "coming_later", "hosts": ["mtggoldfish.com"], "note": "Coming later"},
        {"id": "edhrec", "name": "EDHREC", "status": "coming_later", "hosts": ["edhrec.com"], "note": "Can't import EDHREC pages; use the deck's Archidekt link"},
    ]}
    with conn.cursor() as cur:
        cur.execute("SELECT source, bulk_updated_at, records, loaded_at FROM card.data_versions ORDER BY source")
        srcs = [{"source": s, "bulk_updated_at": u, "records": n, "loaded_at": iso(l)} for s, u, n, l in cur.fetchall()]
    status = {"data_version": analysis["data_version"], "sources": srcs,
              "last_ingest": {"id": 1, "status": "success", "counts": {"cards": 212}, "error": None,
                              "started_at": iso(now - timedelta(days=3)), "finished_at": iso(now - timedelta(days=3, minutes=-2))},
              "services": [{"name": n, "ok": True} for n in ("carddb", "importer", "analysis", "ingest")]}

    OUT.mkdir(parents=True, exist_ok=True)
    for name, data in [("deck-1.json", detail), ("decks.json", decks), ("import-ready.json", ready),
                       ("import-needs-input.json", needs), ("sources.json", sources), ("system-status.json", status)]:
        (OUT / name).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"mock data written: {len(analysis['cards'])} cards, bracket B{b['estimate']}, power {p['score']}, "
          f"{len(analysis['edges'])} edges, {len(gcs)} game changers, {len(b['combos'])} combos")
    _ = by_id


if __name__ == "__main__":
    main()
