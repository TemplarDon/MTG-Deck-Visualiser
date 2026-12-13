"""Scryfall bulk-data helpers: HTTP, file parsing and row builders for the card.* tables.

Ported from docs/archive/pipeline/scryfall_ingest.py. The rules are the same: one call to /bulk-data per run,
a User-Agent and Accept header on every request, 100 ms between API calls, and one retry after a 429.

Row builders return plain tuples in the column order of the matching *_COLUMNS list, so the loader
can COPY them straight into the staging tables.
"""

from __future__ import annotations

import gzip
import json
import os
import sys
import time
from pathlib import Path

import httpx
from psycopg.types.json import Jsonb

API_BASE = os.environ.get("SCRYFALL_API", "https://api.scryfall.com")
USER_AGENT = "MTGDeckVisualiser/0.1"
ACCEPT = "application/json;q=0.9,*/*;q=0.8"
API_MIN_INTERVAL = 0.1  # seconds between api.scryfall.com requests
RETRY_AFTER_429 = 30  # Scryfall limits access for 30 s after a 429

# Layouts that never appear in a decklist. Art-series cards reuse real card names under their own
# oracle_id, so they would shadow the real card.
NON_DECK_LAYOUTS = {"art_series", "token", "double_faced_token", "emblem", "vanguard", "planar", "scheme", "front_card"}
IMAGE_KEYS = ("small", "normal", "large", "png")

CARD_COLUMNS = [
    "oracle_id", "name", "layout", "mana_cost", "cmc", "type_line", "oracle_text", "colors", "color_identity",
    "keywords", "legalities", "legal_commander", "game_changer", "edhrec_rank", "faces", "image_uris", "raw",
]
NAME_COLUMNS = ["name", "oracle_id", "is_exact"]
PRINTING_COLUMNS = [
    "scryfall_id", "oracle_id", "name", "set_code", "collector_number", "lang", "rarity", "released_at", "image_uris",
]
TAG_COLUMNS = ["id", "slug", "label", "type", "description"]
CARD_TAG_COLUMNS = ["oracle_id", "tag_id", "weight"]
RULING_COLUMNS = ["oracle_id", "published_at", "source", "comment"]

_last_api_call = 0.0


def _headers(accept: str) -> dict:
    return {"User-Agent": USER_AGENT, "Accept": accept}


def api_get(path: str):
    """GET a JSON resource from api.scryfall.com, spaced at least API_MIN_INTERVAL apart."""
    global _last_api_call
    url = path if path.startswith("http") else API_BASE + path
    for attempt in range(2):
        wait = API_MIN_INTERVAL - (time.monotonic() - _last_api_call)
        if wait > 0:
            time.sleep(wait)
        _last_api_call = time.monotonic()
        resp = httpx.get(url, headers=_headers(ACCEPT), timeout=60, follow_redirects=True)
        if resp.status_code == 429 and attempt == 0:
            print(f"  429 from Scryfall, waiting {RETRY_AFTER_429}s", file=sys.stderr)
            time.sleep(RETRY_AFTER_429)
            continue
        resp.raise_for_status()
        return resp.json()
    raise RuntimeError("unreachable")


def download(url: str, dest: Path, accept: str = "*/*") -> int:
    """Stream a file to dest (via dest.part, then rename). Returns bytes written."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    with httpx.Client(headers=_headers(accept), timeout=300, follow_redirects=True) as client:
        for attempt in range(2):
            with client.stream("GET", url) as resp:
                if resp.status_code == 429 and attempt == 0:
                    print(f"  429 from {url.split('/')[2]}, waiting {RETRY_AFTER_429}s", file=sys.stderr)
                    time.sleep(RETRY_AFTER_429)
                    continue
                resp.raise_for_status()
                written = 0
                with open(tmp, "wb") as out:
                    for chunk in resp.iter_bytes(1 << 20):
                        out.write(chunk)
                        written += len(chunk)
                tmp.replace(dest)
                return written
    raise RuntimeError("unreachable")


def _open_text(path):
    with open(path, "rb") as f:
        magic = f.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, "rt", encoding="utf-8")


def iter_records(path):
    """Yield objects from a JSON array file or a JSONL file (optionally gzipped), without loading it all."""
    with _open_text(path) as f:
        first = ""
        while not first:
            ch = f.read(1)
            if not ch:
                return
            if not ch.isspace():
                first = ch
        if first != "[":  # JSONL
            line = first + f.readline()
            while line:
                if line.strip():
                    yield json.loads(line)
                line = f.readline()
            return
        decoder = json.JSONDecoder()
        buf = ""
        while True:
            chunk = f.read(1 << 20)
            buf += chunk
            pos = 0
            while True:
                while pos < len(buf) and buf[pos] in " \t\r\n,":
                    pos += 1
                if pos < len(buf) and buf[pos] == "]":
                    return
                try:
                    obj, end = decoder.raw_decode(buf, pos)
                except json.JSONDecodeError:
                    break  # need more data
                yield obj
                pos = end
            buf = buf[pos:]
            if not chunk:
                if buf.strip(" \t\r\n,]"):
                    raise ValueError(f"truncated JSON in {path}")
                return


def card_name(c: dict) -> str:
    """Full card name. Reversible printings repeat one name on both faces, so use the first face's name."""
    faces = c.get("card_faces") or []
    if c.get("layout") == "reversible_card" or (len(faces) > 1 and len({f.get("name") for f in faces}) == 1):
        return faces[0].get("name") or c["name"]
    return c["name"]


def card_oracle_id(c: dict):
    """oracle_id of a card. Reversible cards carry it on their faces, not at the top level."""
    return c.get("oracle_id") or next((f.get("oracle_id") for f in c.get("card_faces") or [] if f.get("oracle_id")), None)


def is_deck_card(c: dict) -> bool:
    """True when the record is a real card that can appear in a decklist."""
    return bool(card_oracle_id(c)) and c.get("layout") not in NON_DECK_LAYOUTS


def card_images(c: dict):
    """(small, normal, large, png) image URLs; the first face's images when the card has none at top level."""
    faces = c.get("card_faces") or []
    uris = c.get("image_uris") or next((f.get("image_uris") for f in faces if f.get("image_uris")), None) or {}
    return tuple(uris.get(k) for k in IMAGE_KEYS)


def card_row(c: dict) -> tuple:
    """One card.cards row, in CARD_COLUMNS order."""
    faces = c.get("card_faces") or []
    legalities = c.get("legalities") or {}
    text = c.get("oracle_text")
    if text is None and faces:
        text = "\n//\n".join(f.get("oracle_text", "") for f in faces)
    image_uris = c.get("image_uris") or next((f.get("image_uris") for f in faces if f.get("image_uris")), None)
    return (
        card_oracle_id(c),
        card_name(c),
        c.get("layout"),
        c.get("mana_cost") or (faces[0].get("mana_cost") if faces else None),
        c.get("cmc"),
        c.get("type_line"),
        text,
        list(c.get("colors") or []),
        list(c.get("color_identity") or []),
        list(c.get("keywords") or []),
        Jsonb(legalities),
        legalities.get("commander") == "legal",
        bool(c.get("game_changer")),
        c.get("edhrec_rank"),
        Jsonb(faces) if faces else None,
        Jsonb(image_uris) if image_uris else None,
        Jsonb(c),
    )


def name_rows(c: dict) -> list:
    """Lookup names for a card, as (name, oracle_id, is_exact) rows in NAME_COLUMNS order.

    The full name (lower-cased) is an exact match. Each face name and each part of "A // B" is a
    fallback, since one face name can belong to several cards ("Fire" is on "Start // Fire" and "Fire // Ice").
    """
    oid = card_oracle_id(c)
    full = card_name(c).lower()
    faces = c.get("card_faces") or []
    parts = [f.get("name") for f in faces if f.get("name")] + card_name(c).split(" // ")
    fallbacks = sorted({p.lower() for p in parts if p} - {full})
    return [(full, oid, True)] + [(n, oid, False) for n in fallbacks]


def printing_row(c: dict) -> tuple:
    """One card.printings row, in PRINTING_COLUMNS order. image_uris keeps only the sizes that exist."""
    images = {k: v for k, v in zip(IMAGE_KEYS, card_images(c)) if v}
    return (
        c["id"],
        card_oracle_id(c),
        card_name(c),
        (c.get("set") or "").lower(),
        c.get("collector_number"),
        c.get("lang"),
        c.get("rarity"),
        c.get("released_at"),
        Jsonb(images),
    )


def tag_rows(t: dict):
    """(tag_row, link_rows) for one Oracle Tag. tag_row is None when the tag has no id or slug.

    tag_row is in TAG_COLUMNS order. link_rows are (oracle_id, tag_id, weight) in CARD_TAG_COLUMNS order.
    Live format: "taggings": [{"oracle_id": ..., "weight": "median"}].
    """
    tid = t.get("id") or t.get("slug")
    if not tid:
        return None, []
    tag = (tid, t.get("slug"), t.get("label"), t.get("type"), t.get("description"))
    links = [
        (x["oracle_id"], tid, x.get("weight"))
        for x in t.get("taggings") or []
        if isinstance(x, dict) and x.get("oracle_id")
    ]
    return tag, links


def ruling_row(r: dict) -> tuple:
    """One card.rulings row, in RULING_COLUMNS order."""
    return (r.get("oracle_id"), r.get("published_at"), r.get("source"), r.get("comment"))
