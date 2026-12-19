"""A fake OpenAI-compatible chat completions server for end-to-end tests of the llm service. No real AI.

Answers /v1/chat/completions with JSON that fits the requested strict schema:
  - card_tags: confirms each card's baseline keywords; the first card in each batch also gets an added
    tag (the first keyword in the enum that it lacks) with a reason.
  - deck_notes: one note per card.
  - deck_review_*: one section per required heading, in order.
Run:  python scripts/fake_openai.py  (port 9000, or FAKE_OPENAI_PORT)
"""

import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer


def card_answer(schema, user):
    cards = json.loads(user)
    enum = schema["properties"]["cards"]["items"]["properties"]["confirm"]["items"]["enum"]
    out = []
    for i, c in enumerate(cards):
        base = sorted({b["keyword"] for b in c.get("baseline", []) if b["keyword"] in enum})
        add = []
        if i == 0:
            extra = next((k for k in enum if k not in base), None)
            if extra:
                add = [{"keyword": extra, "role": "enabler", "reason": "Fake AI: added for the end-to-end test."}]
        out.append({"oracle_id": c["oracle_id"], "confirm": base, "remove": [], "add": add,
                    "note": f"{c['name']} (fake AI note).", "confidence": "high"})
    return {"cards": out}


def notes_answer(user):
    return {"notes": [{"oracle_id": c["oracle_id"], "note": f"{c['name']} (fake AI deck note)."}
                      for c in json.loads(user)["cards"]]}


def review_answer(schema):
    headings = schema["properties"]["sections"]["items"]["properties"]["heading"]["enum"]
    return {"sections": [{"heading": h, "body": f"Fake AI text for {h.lower()}.\n- one point\n- another point"}
                         for h in headings]}


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))))
        fmt = body["response_format"]["json_schema"]
        user = body["messages"][1]["content"]
        if fmt["name"] == "card_tags":
            data = card_answer(fmt["schema"], user)
        elif fmt["name"] == "deck_notes":
            data = notes_answer(user)
        else:
            data = review_answer(fmt["schema"])
        reply = {"model": body["model"], "choices": [{"message": {"role": "assistant", "content": json.dumps(data)}}],
                 "usage": {"prompt_tokens": 1200, "completion_tokens": 300, "prompt_tokens_details": {"cached_tokens": 0}}}
        raw = json.dumps(reply).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = int(os.environ.get("FAKE_OPENAI_PORT", "9000"))
    print(f"fake OpenAI on :{port}", flush=True)
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
