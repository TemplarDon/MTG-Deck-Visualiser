// Mock of the public API for web development and Playwright tests. No dependencies.
// Serves /api/v1/* from the JSON files in mock/data (real analysis output of the Korvold sample deck).
// Port: MOCK_PORT (default 8000, so `pnpm dev` + `pnpm mock` behave like the real stack).
//
// Behaviour worth knowing for tests:
//   GET  /decks/:id                 -> includes ai {state: ready}; three cards carry an AI-added tag (source "ai", with reason)
//   GET  /decks/:id/review          -> a ready summary; ?level=deep -> "off" until POST {level: deep}, then queued, ready ~2 s later
//   GET  /decks/:id/cards/:oracle   -> CardInsight built from deck-1.json (404 for a card not in the deck)
//   POST /imports  {text, name?}                  -> 201 ready, source text, url "" (422 invalid_list if no "1x Name" / "1,Name" lines)
//   POST /imports  url containing "moxfield"      -> 422 unsupported_site (site moxfield)
//                  url containing "edhrec"        -> 422 unsupported_site (site edhrec)
//                  url containing "private"       -> 422 deck_not_public
//                  url containing "nocommander"   -> 201 needs_input (pick a commander)
//                  any other archidekt.com/decks/ -> 201 ready (preview)
//                  anything else                  -> 422 invalid_url
//   POST /imports/:id/answers                     -> 200 done, deck_id 1
//   PUT  /decks/:id/intent                        -> deck with that intent; bracket target/over_by updated
//   GET, POST /decks/:id/suggestions/reasons     -> AI explanations; one asked for is ready about 2 s later
//   GET, POST /decks/:id/chats...                -> deck chat: an answer takes about 3 s and shows its steps on the way.
//                  A question with "fail" fails, one with "limit" is refused with 429. ?chat=off on the list turns it off
//   GET  /decks/:id/balance, /balance/cards      -> data/balance.json (real output for the sample deck)
//   GET  /decks/:id/suggestions                  -> data/suggestions.json (real output for the sample deck, shortened)
//   POST /decks/:id/what-if {add, cut}            -> made-up before and after figures
//   POST /decks/:id/ai-recheck                    -> 202 queued; deck ai is ready again about 2 s later
//   POST /decks/:id/cards/:oracle/ai-recheck      -> same, for one card (404 for a card not in the deck)
import { createServer } from "node:http";
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const load = (name) => JSON.parse(readFileSync(join(here, "data", name), "utf8"));
const port = Number(process.env.MOCK_PORT ?? 8000);

let deck = load("deck-1.json");
// AI mock: the deck shows a finished card pass; a few cards carry AI tags with reasons.
const aiReady = { state: "ready", cards_total: 92, cards_done: 92, message: null };
deck = { ...deck, ai: aiReady };
{
  // Give the first three non-land deck cards an AI-added tag so Card insight has something to show.
  let n = 0;
  for (const c of deck.analysis.cards) {
    if (n >= 3 || c.group === "Land" || c.board === "maybe" || !c.tags.length) continue;
    const kw = deck.analysis.keywords.find((k) => !c.tags.some((t) => t.keyword === k.id));
    if (kw) c.tags = [...c.tags, { keyword: kw.id, role: "payoff", source: "ai", reason: `Benefits from ${kw.name.toLowerCase()} cards in this deck.` }];
    n++;
  }
}
const summary = {
  level: "summary", status: "ready", model: "gpt-6-luna", created_at: new Date().toISOString(), message: null,
  sections: [
    { heading: "Game plan", body: "Build a board of tokens and sacrifice them for value, then drain the table." },
    { heading: "How the themes fit", body: "Token makers feed the sac outlets, and the sacrifice payoffs turn each death into cards or damage." },
    { heading: "Key engines and combos", body: "- Korvold with any sac outlet\n- Cauldron Familiar with Witch's Oven" },
    { heading: "Three weak spots", body: "- Few answers to flyers\n- Light on card draw outside the commander\n- Slow if the commander is removed" },
  ],
};
let deep = { level: "deep", status: "off", message: "Not requested yet." };
// Every mock edge gets the figures the analysis would report for it, and every card its engine reason.
deck.analysis.edges = deck.analysis.edges.map((e) => ({
  ...e,
  breakdown: e.breakdown ?? { relation_weight: 2, role_fit: 1, engine_a: 1, engine_b: 0.35, cost_a: 1, cost_b: 0.8, value: 0.3 },
}));
deck.analysis.cards = deck.analysis.cards.map((c) => ({
  ...c,
  engine_reason: c.engine_reason ?? (c.engine
    ? { decided_by: "rules_text", label: "It has an ability that triggers again and again.", match: "Whenever a creature dies, draw a card." }
    : { decided_by: "rules_text", label: "It only does something once." }),
}));
deck.analysis.deck_themes = deck.analysis.deck_themes ?? [
  { name: "Aristocrats", percent: 40, points: 80, card_count: 30 },
  { name: "Tokens and creatures entering", percent: 25, points: 50, card_count: 20 },
  { name: "Treasure", percent: 15, points: 30, card_count: 12 },
  { name: "Lifedrain", percent: 10, points: 20, card_count: 8 },
  { name: "Graveyard", percent: 10, points: 20, card_count: 8 },
];
function deckNotes() {
  const notes = deck.analysis.cards
    .filter((c) => c.board !== "maybe")
    .map((c) => ({ oracle_id: c.oracle_id, note: `${c.name} feeds this deck's main plan.`, model: "gpt-6-luna" }));
  return { status: "ready", notes };
}
function insight(oracleId) {
  const card = deck.analysis.cards.find((c) => c.oracle_id === oracleId);
  if (!card) return null;
  const names = new Map(deck.analysis.cards.map((c) => [c.oracle_id, c]));
  const links = new Map();
  for (const e of deck.analysis.edges) {
    if (e.a !== oracleId && e.b !== oracleId) continue;
    const other = e.a === oracleId ? e.b : e.a;
    const kw = e.a === oracleId ? e.keyword_a : e.keyword_b;
    if (!links.has(other)) links.set(other, new Set());
    links.get(other).add(kw);
  }
  const pairs = (id) => deck.analysis.edges
    .filter((e) => (e.a === oracleId && e.b === id) || (e.b === oracleId && e.a === id))
    .map((e) => (e.a === oracleId
      ? { keyword: e.keyword_a, partner_keyword: e.keyword_b, breakdown: e.breakdown }
      : { keyword: e.keyword_b, partner_keyword: e.keyword_a, breakdown: e.breakdown }));
  const partners = [...links].map(([id, kws]) => ({ oracle_id: id, name: names.get(id).name, score: names.get(id).score, keywords: [...kws], links: pairs(id) }))
    .sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  const ai = card.tags.some((t) => t.source === "ai")
    ? { oracle_id: oracleId, model: "gpt-6-luna", prompt_version: "card-v1", confirm: card.tags.filter((t) => t.source !== "ai").map((t) => t.keyword),
        remove: [], add: card.tags.filter((t) => t.source === "ai").map((t) => ({ keyword: t.keyword, role: t.role, reason: t.reason })),
        note: `${card.name} is a ${card.type_line.toLowerCase()} that supports the deck's main themes.`, confidence: "high", created_at: new Date().toISOString() }
    : undefined;
  const notes = { GC: "Game Changer: counts toward the Game Changers rule in Bracket check.", COMBO: "Part of a two-card combo, which puts the deck in Bracket 4.",
    MLD: "Mass land denial puts the deck in Bracket 4.", XT: "Extra turn card: counts toward the extra-turn rule." };
  return {
    deck_id: deck.id,
    card: { oracle_id: card.oracle_id, name: card.name, type_line: card.type_line, cmc: card.cmc, mana_cost: card.mana_cost, color_identity: card.color_identity,
      legal_commander: true, game_changer: card.game_changer, image_uris: card.image_uris, oracle_text: "(Oracle text from the card database)", oracle_tags: [] },
    in_deck: card, tags: card.tags, removed_by_ai: [], ai, partners,
    combos: deck.analysis.bracket.combos.filter((c) => c.oracle_ids.includes(oracleId)),
    bracket_notes: card.badges.map((b) => notes[b]).filter(Boolean),
  };
}

// Before and after for the trial list: made-up figures that move with the number of cards.
const suggestions = load("suggestions.json");
const balance = load("balance.json");
// AI explanations: one asked for is queued, then ready about 2 s later. Each page load of a test may ask again.
const reasons = new Map();
const reasonState = () => ({ status: "on", daily_limit: 50, left: Math.max(0, 50 - reasons.size), reasons: [...reasons.values()] });
function askReason({ oracle_id, side }) {
  const list = side === "cut" ? suggestions.cuts : [...suggestions.gaps, ...suggestions.categories].flatMap((g) => g.cards);
  const card = list.find((c) => c.oracle_id === oracle_id);
  if (!card) return null;
  const key = `${side}-${oracle_id}`;
  if (!reasons.has(key)) {
    reasons.set(key, { oracle_id, side, status: "queued" });
    const text = side === "cut" ? `${card.name} does little for the deck's plan.` : `${card.name} helps the deck's plan.`;
    setTimeout(() => reasons.set(key, { oracle_id, side, status: "ready", text }), 2000);
  }
  return reasonState();
}
function whatIf({ add, cut }) {
  const a = deck.analysis;
  const side = (plus, minus) => {
    const total = a.stats.total_cards + plus - minus;
    return {
      total_cards: total, lands: a.stats.lands, avg_mana_value: a.stats.avg_mana_value, bracket: a.bracket.estimate,
      bracket_name: a.bracket.estimate_name, game_changers: 4, power: a.power.score, synergy: 50 + plus * 1.5 + minus * 0.5,
      engine_cards: 49 + plus, combos: a.bracket.combos.length, deck_themes: a.deck_themes,
      health: a.health.map((h) => (h.id === "card_count" && total !== 100
        ? { ...h, status: "fail", message: `The deck has ${total} cards; Commander decks have exactly 100.` } : h)),
    };
  };
  return { deck_version_id: deck.version_id, before: side(0, 0), after: side(add.length, cut.length) };
}

// Deck chat: conversations in memory. Both lists come from the sample suggestions, so the cards are real.
const CHAT_LIMIT = 30;
const chats = new Map();
let nextChatId = 1;
let nextMessageId = 1;
let chatMessagesUsed = 0;
const stamp = () => new Date().toISOString();
const running = (chat) => chat.messages.find((x) => x.status === "queued" || x.status === "running");
const chatCard = (c, role, reason, found = {}) => ({ name: c.name, role, reason, oracle_id: c.oracle_id, image_uris: c.image_uris ?? undefined,
  in_deck: role !== "add", legal: true, fits_colours: true, game_changer: false, checked: true,
  found_by: role === "add" ? "suggestions" : "deck", ...found });
function chatList(off) {
  const list = [...chats.values()].sort((a, b) => b.updated_at.localeCompare(a.updated_at) || b.id - a.id).map((c) => ({
    id: c.id, title: c.title, messages: c.messages.length, in_progress: Boolean(running(c)), created_at: c.created_at, updated_at: c.updated_at }));
  const left = Math.max(0, CHAT_LIMIT - chatMessagesUsed);
  if (off) return { status: "off", message: "AI is off: set LLM_API_KEY in .env, then run docker compose up -d ai-gateway-service.", daily_limit: CHAT_LIMIT, left: 0, chats: list };
  return { status: "on", daily_limit: CHAT_LIMIT, left, chats: list, ...(left ? {} : { message: "Today's messages are used up. They start again at midnight UTC." }) };
}
function askChat(res, chat, { question = "", trial_add = [], trial_cut = [] }) {
  const text = question.trim();
  if (!text) return error(res, 422, "validation_failed", "Write a question first.");
  if (text.length > 2000) return error(res, 422, "validation_failed", "Keep the question under 2,000 characters.");
  if ([...chats.values()].some(running)) return error(res, 409, "chat_busy", "This deck already has a question in progress. Wait for it, or stop it.");
  if (/limit/i.test(text) || chatMessagesUsed >= CHAT_LIMIT) return error(res, 429, "chat_limit", "Today's messages are used up. They start again at midnight UTC.");
  if (!chat) {
    chat = { id: nextChatId++, title: text.slice(0, 80), created_at: stamp(), updated_at: stamp(), messages: [] };
    chats.set(chat.id, chat);
  }
  chatMessagesUsed++;
  chat.updated_at = stamp();
  const message = { id: nextMessageId++, question: text, status: "queued", steps: [], cards: [], deck_version_id: deck.version_id, created_at: stamp() };
  chat.messages.push(message);
  const gapCards = suggestions.gaps.flatMap((g) => g.cards);
  const [add, recalled] = [gapCards.slice(0, 2), gapCards[2]];
  const cut = suggestions.cuts.slice(0, 2);
  const step = (tool, inputs, outcome = "running") => ({ tool, inputs, outcome, ...(outcome === "running" ? {} : { seconds: 0.4 }) });
  const names = { add: add.map((c) => c.name), cut: cut.map((c) => c.name) };
  const later = (ms, change) => setTimeout(() => { if (message.status === "queued" || message.status === "running") change(); }, ms);
  later(300, () => { message.status = "running"; message.steps = [step("get_suggestions", { kind: "add" })]; });
  later(1500, () => { message.steps = [step("get_suggestions", { kind: "add" }, "ok"), step("try_changes", names)]; });
  later(3000, () => {
    message.finished_at = stamp();
    if (/fail/i.test(text)) return Object.assign(message, { status: "failed", error: "The AI did not answer. Try again." });
    const { before, after } = whatIf({ add: names.add, cut: names.cut });
    const plain = (list) => list.map((c) => ({ oracle_id: c.oracle_id, name: c.name }));
    const trial = trial_add.length + trial_cut.length ? ` Your trial list has ${trial_add.length} to add and ${trial_cut.length} to cut.` : "";
    Object.assign(message, {
      status: "done", model: "gpt-6.2-sol", answer: `The deck wants more support for its main theme. Start with ${add[0].name}.\n\n- It is cheap to cast\n- It fits the plan${trial && `\n\n${trial.trim()}`}`,
      steps: [step("get_suggestions", { kind: "add" }, "ok"), step("try_changes", names, "ok")],
      cards: [...add.map((c) => chatCard(c, "add", "It supports the main theme.")), ...cut.map((c) => chatCard(c, "cut", c.reason))],
      // "search" in the question: the first card came from a tag search, the second was named, and no search found the third.
      ...(/search/i.test(text) ? { cards: [
        chatCard(add[0], "add", "It supports the main theme.", { found_by: "search", search: { oracle_tags: ["ramp"], max_mana_value: 3 } }),
        chatCard(add[1], "add", "It is what you asked about.", { found_by: "question" }),
        chatCard(recalled, "add", "A card the AI remembered.", { found_by: undefined, checked: false, problem: "not_found" }),
        ...cut.map((c) => chatCard(c, "cut", c.reason))] } : {}),
      // "like" in the question: cards like a named card, then cards by what they do.
      ...(/\blike\b/i.test(text) ? {
        steps: [step("find_similar", { card: cut[0].name, max_mana_value: 3 }, "ok"), step("find_cards", { about: "cast cards from opponents" }, "ok"),
          step("find_cards", { tags: ["theft-cast", "tutor-from-opponent"] }, "ok")],
        cards: [
          chatCard(add[0], "add", "It does what the other card does.", { found_by: "search", search: { like_card: cut[0].name, max_mana_value: 3 } }),
          chatCard(add[1], "add", "It casts what it steals.", { found_by: "search", search: { oracle_tags: ["theft-cast", "tutor-from-opponent"] } }),
          chatCard(recalled, "add", "Its text has the words.", { found_by: "search", search: { words: "cast card opponent" } })] } : {}),
      changes: { add: plain(add), cut: plain(cut), before, after, matches_answer: true },
    });
  });
  return send(res, 202, chat);
}

function send(res, status, body) {
  res.writeHead(status, { "Content-Type": "application/json" });
  res.end(body === undefined ? "" : JSON.stringify(body));
}
const error = (res, status, code, message, extra = {}) => send(res, status, { error: { code, message, ...extra } });

// A forced card pass: the deck's ai status is queued at once and ready about 2 s later.
function recheckPass(res) {
  deck = { ...deck, ai: { state: "queued", cards_total: 92, cards_done: 0, message: null } };
  setTimeout(() => {
    deck = { ...deck, ai: aiReady };
  }, 2000);
  return send(res, 202, deck.ai);
}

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
    if (req.method === "GET" && m(/^\/decks\/\d+\/balance$/)) return send(res, 200, balance.balance);
    if (req.method === "GET" && m(/^\/decks\/\d+\/balance\/cards$/)) {
      // A trial card from the Suggestions page comes back too; here it always pays off the first row.
      const known = new Set(balance.cards.cards.map((c) => c.oracle_id));
      const extra = (url.searchParams.get("trial") ?? "").split(",").filter((id) => id && !known.has(id))
        .map((id) => ({ oracle_id: id, name: "Trial card", enabler_of: [], payoff_of: [balance.balance.rows[0].keyword] }));
      return send(res, 200, { ...balance.cards, cards: [...balance.cards.cards, ...extra] });
    }
    if (req.method === "GET" && m(/^\/decks\/\d+\/suggestions$/)) return send(res, 200, suggestions);
    if (req.method === "GET" && m(/^\/decks\/\d+\/suggestions\/reasons$/)) return send(res, 200, reasonState());
    if (req.method === "POST" && m(/^\/decks\/\d+\/suggestions\/reasons$/)) {
      const state = askReason(await readBody(req));
      return state ? send(res, 202, state) : error(res, 422, "validation_failed", "That card isn't on the deck's suggestions any more. Reload the page.");
    }
    if (req.method === "POST" && m(/^\/decks\/\d+\/what-if$/)) return send(res, 200, whatIf(await readBody(req)));
    if (m(/^\/decks\/\d+\/chats$/)) {
      if (req.method === "GET") return send(res, 200, chatList(url.searchParams.get("chat") === "off"));
      if (req.method === "POST") return askChat(res, null, await readBody(req));
    }
    const chatPath = m(/^\/decks\/\d+\/chats\/(\d+)(\/messages|\/stop)?$/);
    if (chatPath) {
      const chat = chats.get(Number(chatPath[1]));
      if (!chat) return error(res, 404, "not_found", "Conversation not found.");
      if (req.method === "GET" && !chatPath[2]) return send(res, 200, chat);
      if (req.method === "DELETE" && !chatPath[2]) return chats.delete(chat.id), send(res, 204);
      if (req.method === "POST" && chatPath[2] === "/messages") return askChat(res, chat, await readBody(req));
      if (req.method === "POST" && chatPath[2] === "/stop") {
        const message = running(chat);
        // Like the real one: a waiting question ends at once, a running one when its step is done.
        const end = () => message && ["queued", "running"].includes(message.status) && Object.assign(message, { status: "stopped", finished_at: stamp() });
        if (message?.status === "queued") end();
        else setTimeout(end, 700);
        return send(res, 200, chat);
      }
    }
    // Re-check: the card pass goes queued, then ready about 2 s later (the deck's ai status shows both).
    if (req.method === "POST" && m(/^\/decks\/\d+\/ai-recheck$/)) return recheckPass(res);
    if (req.method === "POST" && m(/^\/decks\/\d+\/cards\/[^/]+\/ai-recheck$/)) {
      const id = decodeURIComponent(p.split("/")[4]);
      return insight(id) ? recheckPass(res) : error(res, 404, "not_found", "That card isn't in this deck.");
    }
    if (req.method === "GET" && m(/^\/decks\/\d+\/notes$/)) return send(res, 200, deckNotes());
    if (req.method === "GET" && m(/^\/decks\/\d+\/review$/)) {
      return send(res, 200, url.searchParams.get("level") === "deep" ? deep : summary);
    }
    if (req.method === "POST" && m(/^\/decks\/\d+\/review$/)) {
      const b = await readBody(req);
      if (b.level === "deep") {
        deep = { level: "deep", status: "queued", message: null };
        // The mock finishes the deep review two seconds later.
        setTimeout(() => {
          deep = { ...summary, level: "deep", model: "gpt-6.2-sol", sections: [...summary.sections,
            { heading: "Cuts and adds toward your target bracket", body: "- Cut Demonic Tutor: a Game Changer over your target." },
            { heading: "Mulligan and early turns", body: "Keep hands with a sac outlet and two lands." }] };
        }, 2000);
        return send(res, 202, deep);
      }
      return send(res, 202, summary);
    }
    if (req.method === "GET" && m(/^\/decks\/\d+\/cards\/[^/]+$/)) {
      const id = decodeURIComponent(p.split("/").pop());
      const i = insight(id);
      return i ? send(res, 200, i) : error(res, 404, "not_found", "That card isn't in this deck.");
    }
    if (req.method === "GET" && p === "/import/sources") return send(res, 200, load("sources.json"));
    if (req.method === "POST" && p === "/imports") {
      const body = await readBody(req);
      if (typeof body.text === "string") {
        // A pasted list or file: lines like "1x Sol Ring" or "1,\"Sol Ring\"" count as cards. No card lines is a 422.
        const cardLines = body.text.split(/\r?\n/).filter((l) => /^\s*\d+x?[ ,]/.test(l));
        if (cardLines.length === 0) return error(res, 422, "invalid_list", "No cards found in this list. Each card needs a line like 1x Sol Ring, or a CSV line like 1,\"Sol Ring\".");
        const preview = { ...load("import-ready.json").preview, deck_name: body.name || load("import-ready.json").preview.deck_name };
        return send(res, 201, { ...load("import-ready.json"), url: "", source: "text", preview });
      }
      const { url: link = "" } = body;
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
