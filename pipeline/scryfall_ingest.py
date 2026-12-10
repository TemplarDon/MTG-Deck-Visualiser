#!/usr/bin/env python3
"""Scryfall bulk-data ingestion for MTG Deck Visualiser.

Downloads Scryfall's bulk files and loads them into a local SQLite database:

  cards        one row per unique card (oracle_id), from "oracle_cards"
  printings    one row per printing (Scryfall id), from "default_cards"
  names        lowercase name -> oracle_id, including each face of multi-face cards
  tags         Scryfall Oracle Tags (functional tags such as ramp, removal), from "oracle_tags"
  card_tags    oracle_id -> tag
  rulings      optional, from "rulings"
  bulk_meta    which version of each bulk file is loaded (for incremental runs)

Scryfall rules this follows (https://scryfall.com/docs/api, /docs/api/rate-limits):
  * Every request sends a User-Agent naming the app and version, and an Accept header.
  * api.scryfall.com is called once per run (GET /bulk-data). Calls to it are spaced
    at least 100 ms apart, and a 429 waits 30 s before one retry.
  * The files themselves come from data.scryfall.io, which has no rate limit.
  * A file is only re-downloaded when its updated_at changes (bulk data refreshes
    every 12 hours; weekly runs are enough for gameplay data).

Standard library only. Python 3.9+.

Usage:
  python scryfall_ingest.py                  # download what changed and load it
  python scryfall_ingest.py --verify         # print counts and sample lookups
  python scryfall_ingest.py --types oracle_cards,oracle_tags
"""

import argparse
import gzip
import json
import os
import sqlite3
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API_BASE = os.environ.get("SCRYFALL_API", "https://api.scryfall.com")
USER_AGENT = "MTGDeckVisualiser/0.1"
ACCEPT = "application/json;q=0.9,*/*;q=0.8"
API_MIN_INTERVAL = 0.1  # seconds between api.scryfall.com requests
RETRY_AFTER_429 = 30  # Scryfall limits access for 30 s after a 429

DEFAULT_TYPES = ["oracle_cards", "default_cards", "oracle_tags", "rulings"]
KEEP_RAW_PRINTINGS = False  # full JSON per printing roughly triples the database size

_last_api_call = 0.0


def _request(url, accept=ACCEPT):
    return urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": accept, "Accept-Encoding": "gzip"},
    )


def api_get(path):
    """GET a JSON resource from api.scryfall.com, respecting the rate limit."""
    global _last_api_call
    url = path if path.startswith("http") else API_BASE + path
    for attempt in range(2):
        wait = API_MIN_INTERVAL - (time.monotonic() - _last_api_call)
        if wait > 0:
            time.sleep(wait)
        _last_api_call = time.monotonic()
        try:
            with urllib.request.urlopen(_request(url), timeout=60) as resp:
                body = resp.read()
                if resp.headers.get("Content-Encoding") == "gzip":
                    body = gzip.decompress(body)
                return json.loads(body)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt == 0:
                print(f"  429 from Scryfall, waiting {RETRY_AFTER_429}s", file=sys.stderr)
                time.sleep(RETRY_AFTER_429)
                continue
            raise
    raise RuntimeError("unreachable")


def download(url, dest):
    """Stream a bulk file to disk. Returns bytes written."""
    tmp = dest.with_suffix(dest.suffix + ".part")
    written = 0
    with urllib.request.urlopen(_request(url, accept="*/*"), timeout=300) as resp, open(tmp, "wb") as out:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            out.write(chunk)
            written += len(chunk)
    tmp.replace(dest)
    return written


def _open_text(path):
    with open(path, "rb") as f:
        magic = f.read(2)
    if magic == b"\x1f\x8b":
        return gzip.open(path, "rt", encoding="utf-8")
    return open(path, "rt", encoding="utf-8")


def iter_records(path):
    """Yield objects from a JSON array file or a JSONL file, without loading it all."""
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


SCHEMA = """
CREATE TABLE IF NOT EXISTS bulk_meta (type TEXT PRIMARY KEY, updated_at TEXT, size INTEGER, records INTEGER, loaded_at TEXT);
CREATE TABLE IF NOT EXISTS cards (
  oracle_id TEXT PRIMARY KEY, name TEXT NOT NULL, layout TEXT, mana_cost TEXT, cmc REAL,
  type_line TEXT, oracle_text TEXT, colors TEXT, color_identity TEXT, keywords TEXT,
  legalities TEXT, edhrec_rank INTEGER, raw TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS printings (
  id TEXT PRIMARY KEY, oracle_id TEXT, name TEXT, set_code TEXT, collector_number TEXT, lang TEXT,
  rarity TEXT, released_at TEXT, image_small TEXT, image_normal TEXT, image_large TEXT, image_png TEXT,
  raw TEXT);
CREATE INDEX IF NOT EXISTS printings_set_num ON printings(set_code, collector_number);
CREATE INDEX IF NOT EXISTS printings_oracle ON printings(oracle_id);
CREATE TABLE IF NOT EXISTS names (name TEXT NOT NULL, oracle_id TEXT NOT NULL, exact INTEGER NOT NULL, PRIMARY KEY (name, oracle_id));
CREATE TABLE IF NOT EXISTS tags (id TEXT PRIMARY KEY, slug TEXT, label TEXT, type TEXT, description TEXT, raw TEXT);
CREATE INDEX IF NOT EXISTS tags_slug ON tags(slug);
CREATE TABLE IF NOT EXISTS card_tags (oracle_id TEXT NOT NULL, tag_id TEXT NOT NULL, weight TEXT, PRIMARY KEY (oracle_id, tag_id));
CREATE INDEX IF NOT EXISTS card_tags_tag ON card_tags(tag_id);
CREATE TABLE IF NOT EXISTS rulings (oracle_id TEXT, published_at TEXT, source TEXT, comment TEXT);
"""
SCHEMA_VERSION = 4  # bump when a table's shape changes; older tables are dropped and reloaded


def migrate(db):
    if db.execute("PRAGMA user_version").fetchone()[0] >= SCHEMA_VERSION:
        return
    for table in ("cards", "names", "printings", "tags", "card_tags", "rulings", "bulk_meta"):
        db.execute(f"DROP TABLE IF EXISTS {table}")
    db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
    db.commit()


def card_name(c):
    # Reversible printings repeat one name on both faces ("Lightning Bolt // Lightning Bolt").
    faces = c.get("card_faces", [])
    if c.get("layout") == "reversible_card" or (len(faces) > 1 and len({f.get("name") for f in faces}) == 1):
        return faces[0].get("name") or c["name"]
    return c["name"]


# Layouts that never appear in a decklist. Art-series cards in particular reuse real card names
# ("Lightning Bolt // Lightning Bolt") under their own oracle_id, so they would shadow the real card.
NON_DECK_LAYOUTS = {"art_series", "token", "double_faced_token", "emblem", "vanguard", "planar", "scheme", "front_card"}


def card_oracle_id(c):
    # Reversible cards carry oracle_id on their faces, not at the top level.
    return c.get("oracle_id") or next((f.get("oracle_id") for f in c.get("card_faces", []) if f.get("oracle_id")), None)


def card_images(c):
    uris = c.get("image_uris") or next((f.get("image_uris") for f in c.get("card_faces", []) if f.get("image_uris")), None) or {}
    return uris.get("small"), uris.get("normal"), uris.get("large"), uris.get("png")


def load_oracle_cards(db, path):
    db.execute("DELETE FROM cards")
    db.execute("DELETE FROM names")
    n = 0
    for c in iter_records(path):
        oid = card_oracle_id(c)
        if not oid or c.get("layout") in NON_DECK_LAYOUTS:
            continue
        faces = c.get("card_faces", [])
        text = c.get("oracle_text")
        if text is None and faces:
            text = "\n//\n".join(f.get("oracle_text", "") for f in faces)
        db.execute(
            "INSERT OR REPLACE INTO cards VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (oid, card_name(c), c.get("layout"), c.get("mana_cost") or (faces[0].get("mana_cost") if faces else None),
             c.get("cmc"), c.get("type_line"), text, json.dumps(c.get("colors")), json.dumps(c.get("color_identity")),
             json.dumps(c.get("keywords", [])), json.dumps(c.get("legalities", {})), c.get("edhrec_rank"), json.dumps(c)),
        )
        # The full name is an exact match; each face name ("Fire", "Insectile Aberration") is a
        # fallback, since one face name can belong to several cards ("Start // Fire", "Fire // Ice").
        full = card_name(c)
        db.execute("INSERT OR IGNORE INTO names VALUES (?,?,1)", (full.lower(), oid))
        for nm in {*(f.get("name") for f in faces if f.get("name")), *full.split(" // ")} - {full}:
            db.execute("INSERT OR IGNORE INTO names VALUES (?,?,0)", (nm.lower(), oid))
        n += 1
    return n


def load_default_cards(db, path):
    db.execute("DELETE FROM printings")
    n = 0
    for c in iter_records(path):
        db.execute(
            "INSERT OR REPLACE INTO printings VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (c["id"], card_oracle_id(c), card_name(c), (c.get("set") or "").lower(), c.get("collector_number"),
             c.get("lang"), c.get("rarity"), c.get("released_at"), *card_images(c),
             json.dumps(c) if KEEP_RAW_PRINTINGS else None),
        )
        n += 1
    return n


def _tag_links(t):
    """(oracle_id, weight) pairs for a tag. Live format: "taggings": [{"oracle_id": ..., "weight": "median"}]."""
    for x in t.get("taggings") or []:
        if isinstance(x, dict) and x.get("oracle_id"):
            yield x["oracle_id"], x.get("weight")


def load_oracle_tags(db, path):
    db.execute("DELETE FROM tags")
    db.execute("DELETE FROM card_tags")
    n = links = 0
    keys_seen = set()
    for t in iter_records(path):
        keys_seen.update(t.keys())
        tid = t.get("id") or t.get("slug")
        if not tid:
            continue
        db.execute("INSERT OR REPLACE INTO tags VALUES (?,?,?,?,?,?)",
                   (tid, t.get("slug"), t.get("label"), t.get("type"), t.get("description"),
                    json.dumps({k: v for k, v in t.items() if k != "taggings"})))
        for oid, weight in _tag_links(t):
            db.execute("INSERT OR IGNORE INTO card_tags VALUES (?,?,?)", (oid, tid, weight))
            links += 1
        n += 1
    print(f"  oracle_tags fields seen: {sorted(keys_seen)}")
    print(f"  {links} card-tag links")
    return n


def load_rulings(db, path):
    db.execute("DELETE FROM rulings")
    n = 0
    for r in iter_records(path):
        db.execute("INSERT INTO rulings VALUES (?,?,?,?)",
                   (r.get("oracle_id"), r.get("published_at"), r.get("source"), r.get("comment")))
        n += 1
    return n


LOADERS = {
    "oracle_cards": load_oracle_cards,
    "default_cards": load_default_cards,
    "oracle_tags": load_oracle_tags,
    "rulings": load_rulings,
}


def ingest(db_path, cache_dir, types, force=False):
    cache_dir.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(db_path)
    migrate(db)
    db.executescript(SCHEMA)
    started = time.monotonic()
    loaded_any = False
    listing = api_get("/bulk-data")
    available = {b["type"]: b for b in listing["data"]}
    print(f"Scryfall lists {len(available)} bulk files: {', '.join(sorted(available))}")
    for t in types:
        b = available.get(t)
        if not b:
            print(f"- {t}: not offered by Scryfall, skipped")
            continue
        row = db.execute("SELECT updated_at FROM bulk_meta WHERE type=?", (t,)).fetchone()
        if row and row[0] == b["updated_at"] and not force:
            print(f"- {t}: already at {b['updated_at']}, skipped")
            continue
        url = b.get("jsonl_download_uri") or b["download_uri"]
        dest = cache_dir / (t + (".jsonl" if url.endswith(".jsonl") or ".jsonl" in url else ".json"))
        t0 = time.monotonic()
        size = download(url, dest)
        print(f"- {t}: downloaded {size / 1e6:.1f} MB from {url.split('/')[2]} in {time.monotonic() - t0:.1f}s")
        t0 = time.monotonic()
        with db:
            count = LOADERS[t](db, dest)
            db.execute("INSERT OR REPLACE INTO bulk_meta VALUES (?,?,?,?,datetime('now'))",
                       (t, b["updated_at"], b.get("size"), count))
        loaded_any = True
        print(f"  loaded {count} records in {time.monotonic() - t0:.1f}s (Scryfall updated_at {b['updated_at']})")
    if loaded_any:
        db.execute("VACUUM")  # reclaim space left by the reload
    db.close()
    print(f"Done in {time.monotonic() - started:.1f}s; api.scryfall.com was called once.")


def verify(db_path, min_cards=25000):
    db = sqlite3.connect(db_path)
    q = lambda sql, *a: db.execute(sql, a).fetchall()
    ok = True

    def check(label, cond, detail=""):
        nonlocal ok
        ok &= bool(cond)
        print(f"[{'PASS' if cond else 'FAIL'}] {label}{(': ' + str(detail)) if detail else ''}")

    for t, upd, recs in q("SELECT type, updated_at, records FROM bulk_meta ORDER BY type"):
        print(f"  {t}: {recs} records, Scryfall version {upd}")
    cards = q("SELECT COUNT(*) FROM cards")[0][0]
    check("oracle cards loaded", cards >= min_cards, cards)
    prints = q("SELECT COUNT(*) FROM printings")[0][0]
    check("printings loaded", prints > cards, prints)
    # How deck parsing should resolve a name: exact full-name matches win; face names are the fallback.
    def lookup(name):
        rows = q("SELECT c.name, n.exact FROM names n JOIN cards c USING(oracle_id) WHERE n.name=?", name.lower())
        exact = sorted(r[0] for r in rows if r[1])
        return exact or sorted(r[0] for r in rows)

    expected = {
        "sol ring": ["Sol Ring"],
        "lightning bolt": ["Lightning Bolt"],  # not "Emeritus of Conflict // Lightning Bolt"
        "fire // ice": ["Fire // Ice"],
        "fire": ["Fire // Ice", "Start // Fire"],  # genuinely ambiguous: the parser must ask
        "delver of secrets": ["Delver of Secrets // Insectile Aberration"],
        "insectile aberration": ["Delver of Secrets // Insectile Aberration"],
        "bounty hunter": ["Bounty Hunter"],  # front_card helper cards reuse real names
        "cunning": ["Cunning"],
    }
    for name, want in expected.items():
        hits = lookup(name)
        check(f"name lookup '{name}' returns exactly {want}", hits == want, " | ".join(hits))
    dupes = q("SELECT COUNT(*) FROM (SELECT name FROM names WHERE exact=1 GROUP BY name HAVING COUNT(*) > 1)")[0][0]
    print(f"  full names shared by more than one card: {dupes}")
    doubled = q("SELECT name FROM cards WHERE instr(name, ' // ') > 0 "
                "AND substr(name, 1, instr(name, ' // ') - 1) = substr(name, instr(name, ' // ') + 4) LIMIT 5")
    check("no doubled names like 'X // X'", not doubled, ", ".join(r[0] for r in doubled))
    hit = q("SELECT name, image_normal FROM printings WHERE set_code='c21' AND collector_number='263'")
    check("printing lookup 'Sol Ring (C21) 263'", hit and hit[0][0] == "Sol Ring", hit[0][0] if hit else "")
    check("printing has image URL", hit and (hit[0][1] or "").startswith("https://cards.scryfall.io/"),
          hit[0][1] if hit else "")
    kw = q("SELECT keywords FROM cards WHERE name='Serra Angel'")
    check("keywords present (Serra Angel)", kw and "Flying" in kw[0][0], kw[0][0] if kw else "")
    nkw = q("SELECT COUNT(*) FROM cards WHERE keywords <> '[]'")[0][0]
    print(f"  cards with at least one keyword: {nkw} of {cards}")
    ntags = q("SELECT COUNT(*) FROM tags")[0][0]
    nlinks = q("SELECT COUNT(*) FROM card_tags")[0][0]
    check("oracle tags loaded", ntags > 0 or nlinks > 0, f"{ntags} tags, {nlinks} card links")
    sol = q("""SELECT COALESCE(t.slug, t.label, ct.tag_id) || COALESCE(' (' || ct.weight || ')', '') FROM card_tags ct
               JOIN names n ON n.oracle_id = ct.oracle_id AND n.exact = 1
               LEFT JOIN tags t ON t.id = ct.tag_id WHERE n.name='sol ring' LIMIT 15""")
    check("Sol Ring has tags", sol, ", ".join(r[0] for r in sol))
    db.close()
    print("ALL CHECKS PASSED" if ok else "SOME CHECKS FAILED")
    return ok


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--db", default="data/cards.sqlite")
    p.add_argument("--cache", default="data/bulk")
    p.add_argument("--types", default=",".join(DEFAULT_TYPES))
    p.add_argument("--force", action="store_true", help="re-download even if unchanged")
    p.add_argument("--verify", action="store_true", help="only run checks on an existing database")
    p.add_argument("--keep-raw-printings", action="store_true", help="store full JSON per printing (much larger)")
    p.add_argument("--min-cards", type=int, default=25000, help="expected minimum unique cards")
    a = p.parse_args()
    global KEEP_RAW_PRINTINGS
    KEEP_RAW_PRINTINGS = a.keep_raw_printings
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # Windows consoles default to cp1252
    Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    if not a.verify:
        ingest(a.db, Path(a.cache), [t.strip() for t in a.types.split(",") if t.strip()], a.force)
    sys.exit(0 if verify(a.db, a.min_cards) else 1)


if __name__ == "__main__":
    main()
