"""Writes the answers of deck-analysis-service that the chat tests replay, as one JSON object to stdout.

Two decks: "full" is the Korvold deck in fixtures/archidekt, "unfinished" is its commander and 59 of its other cards.
Run after a change to the analysis contracts, on the test database:
  bash scripts/test-db.sh mtg_test_analysis
  docker compose -f docker-compose.yml -f docker-compose.dev.yml run --rm --no-deps -T -e DATABASE_URL=postgres://postgres:dev_postgres@db:5432/mtg_test_analysis \
    deck-analysis-service python - < scripts/chat_fixtures.py > services/ai-gateway-service/llm/tests/data/chat_analysis.json
"""

import json
import sys

from fastapi.testclient import TestClient

from analysis.app import app

if "/mtg_test" not in __import__("os").environ["DATABASE_URL"]:
    sys.exit("DATABASE_URL must be a test database.")

entries = json.load(open("/app/fixtures/archidekt/deck-public.json", encoding="utf-8"))["cards"]
cards = [{"oracle_id": e["card"]["oracleCard"]["uid"], "qty": e["quantity"],
          "board": "commander" if "Commander" in e["categories"] else "main"} for e in entries]
commander = [c for c in cards if c["board"] == "commander"]
others = sorted((c for c in cards if c["board"] != "commander"), key=lambda c: c["oracle_id"])
singles = [c for c in others if c["qty"] == 1]
settings, client, out = {"extra_turn_threshold": 2}, TestClient(app), {}


def ok(response):
    assert response.status_code == 200, response.text
    return response.json()


for number, (name, chosen) in enumerate({"full": cards, "unfinished": commander + singles[:59]}.items(), 9_876_541):
    intent = {"target_bracket": 3}
    analysis = ok(client.post("/analyse", json={"deck_version_id": number, "cards": chosen, "intent": intent, "settings": settings}))
    url = f"/analysis/{number}"
    suggestions = ok(client.get(url + "/suggestions/engine?target_bracket=3"))
    add, cut = suggestions["categories"][0]["cards"][0]["oracle_id"], suggestions["cuts"][0]["oracle_id"]
    # Smaller file: the strongest links only, and no pictures.
    analysis["edges"] = sorted(analysis["edges"], key=lambda e: (-(e.get("strength") or 0), e["a"], e["b"], e["keyword_a"]))[:200]
    for item in analysis["edges"] + analysis["cards"]:
        item.pop("breakdown", None), item.pop("image_uris", None)
    out[name] = {
        "analysis": analysis, "suggestions": suggestions,
        "what_if": ok(client.post(url + "/what-if", json={"add": [add], "cut": [cut], "intent": intent, "settings": settings})),
        "search": ok(client.post(url + "/search", json={"job": "ramp", "limit": 5})),
    }
print(json.dumps(out, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
