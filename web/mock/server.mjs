// Mock of the public API for web development and Playwright tests. No dependencies.
// Serves /api/v1/* from the JSON files in mock/data (real analysis output of the Korvold sample deck).
// Port: MOCK_PORT (default 8000, so `pnpm dev` + `pnpm mock` behave like the real stack).
//
// Behaviour worth knowing for tests:
//   POST /imports  url containing "moxfield"      -> 422 unsupported_site (site moxfield)
//                  url containing "edhrec"        -> 422 unsupported_site (site edhrec)
//                  url containing "private"       -> 422 deck_not_public
//                  url containing "nocommander"   -> 201 needs_input (pick a commander)
//                  any other archidekt.com/decks/ -> 201 ready (preview)
//                  anything else                  -> 422 invalid_url
//   POST /imports/:id/answers                     -> 200 done, deck_id 1
//   PUT  /decks/:id/intent                        -> deck with that intent; bracket target/over_by updated
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const load = (name) => JSON.parse(readFileSync(join(here, "data", name), "utf8"));
const port = Number(process.env.MOCK_PORT ?? 8000);

let deck = load("deck-1.json");

function send(res, status, body) {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(body === undefined ? "" : JSON.stringify(body));
}
const error = (res, status, code, message, extra = {}) => send(res, status, { error: { code, message, ...extra } });

function readBody(req) {
  return new Promise((resolve) => {
    let s = "";
    req.on("data", (c) => (s += c));
    req.on("end", () => resolve(s ? JSON.parse(s) : {}));
  });
}

function focus(oracleId) {
  const cards = new Map(deck.analysis.cards.map((c) => [c.oracle_id, c]));
  const center = cards.get(oracleId);
  if (!center || center.board === "maybe" || center.group === "Land") return null;
  const edges = deck.analysis.edges.filter((e) => e.a === oracleId || e.b === oracleId);
  const linked = new Set(edges.map((e) => (e.a === oracleId ? e.b : e.a)));
  const groups = new Map();
  for (const e of edges) {
    const kw = e.a === oracleId ? e.keyword_a : e.keyword_b;
    const other = e.a === oracleId ? e.b : e.a;
    if (!groups.has(kw)) groups.set(kw, new Set());
    groups.get(kw).add(other);
  }
  const better = deck.analysis.cards.filter((c) => c.board !== "maybe" && c.group !== "Land" && c.links > center.links).length;
  return {
    center: oracleId,
    rank: better + 1,
    nodes: [
      { oracle_id: oracleId, name: center.name, depth: 0, score: center.score },
      ...[...linked].map((id) => ({ oracle_id: id, name: cards.get(id).name, depth: 1, score: cards.get(id).score })),
    ],
    edges,
    groups: [...groups].map(([keyword, ids]) => ({ keyword, oracle_ids: [...ids] })),
  };
}

const server = createServer(async (req, res) => {
  const url = new URL(req.url, "http://localhost");
  const p = url.pathname.replace(/^\/api\/v1/, "");
  const m = (re) => p.match(re);
  try {
    if (req.method === "GET" && p === "/health") return send(res, 200, { status: "ok" });
    if (req.method === "GET" && p === "/decks") return send(res, 200, load("decks.json"));
    if (req.method === "GET" && m(/^\/decks\/\d+$/)) return send(res, 200, deck);
    if (req.method === "PATCH" && m(/^\/decks\/\d+$/)) {
      const b = await readBody(req);
      deck = { ...deck, name: b.name ?? deck.name };
      return send(res, 200, load("decks.json").decks[0]);
    }
    if (req.method === "DELETE" && m(/^\/decks\/\d+$/)) return send(res, 204);
    if (req.method === "PUT" && m(/^\/decks\/\d+\/intent$/)) {
      const intent = await readBody(req);
      const b = deck.analysis.bracket;
      const target = intent.target_bracket ?? null;
      const over = target == null ? 0 : Math.max(0, b.estimate - target);
      const cut = over > 0 ? [...new Set(b.rules.filter((r) => r.floor != null && r.floor > target).flatMap((r) => r.oracle_ids))] : [];
      deck = { ...deck, intent, analysis: { ...deck.analysis, bracket: { ...b, target, over_by: over, cards_to_cut: cut } } };
      return send(res, 200, deck);
    }
    if (req.method === "POST" && m(/^\/decks\/\d+\/reimport$/)) return send(res, 200, { deck_id: 1, version_id: deck.version_id, changed: false });
    if (req.method === "GET" && m(/^\/decks\/\d+\/synergy\/focus$/)) {
      const f = focus(url.searchParams.get("oracle_id"));
      return f ? send(res, 200, f) : error(res, 404, "not_found", "That card isn't in this deck's synergy graph.");
    }
    if (req.method === "GET" && p === "/import/sources") return send(res, 200, load("sources.json"));
    if (req.method === "POST" && p === "/imports") {
      const { url: link = "" } = await readBody(req);
      if (link.includes("moxfield")) return error(res, 422, "unsupported_site", "Moxfield links aren't supported yet. Only Archidekt links work in this version.", { site: "moxfield" });
      if (link.includes("edhrec")) return error(res, 422, "unsupported_site", "EDHREC links can't be imported. Open the deck on Archidekt and paste that link.", { site: "edhrec" });
      if (link.includes("private")) return error(res, 422, "deck_not_public", "This deck is private or doesn't exist. Make it public or unlisted on Archidekt and try again.");
      if (link.includes("nocommander")) return send(res, 201, { ...load("import-needs-input.json"), url: link });
      if (/archidekt\.com\/decks\/\d+/.test(link)) return send(res, 201, { ...load("import-ready.json"), url: link });
      return error(res, 422, "invalid_url", "Only Archidekt deck links work in this version, like https://archidekt.com/decks/123456.");
    }
    if (req.method === "GET" && m(/^\/imports\/\d+$/)) return send(res, 200, load("import-ready.json"));
    if (req.method === "POST" && m(/^\/imports\/\d+\/answers$/)) {
      const b = await readBody(req);
      const imp = load("import-ready.json");
      if (b.intent) deck = { ...deck, intent: b.intent };
      return send(res, 200, { ...imp, status: "done", deck_id: 1, pending_choices: undefined });
    }
    if (req.method === "GET" && p === "/system/status") return send(res, 200, load("system-status.json"));
    if (req.method === "POST" && p === "/system/ingest") return send(res, 202, { id: 2, status: "running", started_at: new Date().toISOString() });
    if (req.method === "GET" && p === "/settings") return send(res, 200, { extra_turn_threshold: 2 });
    if (req.method === "PUT" && p === "/settings") return send(res, 200, await readBody(req));
    return error(res, 404, "not_found", `Mock has no route for ${req.method} ${p}`);
  } catch (e) {
    return error(res, 500, "internal", String(e));
  }
});

server.listen(port, "127.0.0.1", () => console.log(`mock api on http://127.0.0.1:${port}/api/v1`));
