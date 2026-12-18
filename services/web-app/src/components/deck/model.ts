/**
 * Pure helpers for the Deck overview: grouping, sums and wording. No React in here, so the page
 * components stay small. Every number shown on the page is computed here from the API's analysis.
 */
import type { AnalysedCard, Bracket, BracketRule, KeywordDef, Power, SynergyEdge } from "@/api/client";

export type GroupMode = "type" | "keyword" | "category" | "mv";
export type Combo = Bracket["combos"][number];
export type Tone = "ok" | "warn" | "bad";

export const GROUP_MODES: { id: GroupMode; label: string }[] = [
  { id: "type", label: "Type" },
  { id: "keyword", label: "Keyword" },
  { id: "category", label: "Category" },
  { id: "mv", label: "Mana value" },
];

/** Type stack order, as in AnalysedCard.group. */
export const TYPE_ORDER = [
  "Commander",
  "Creature",
  "Planeswalker",
  "Battle",
  "Artifact",
  "Enchantment",
  "Instant",
  "Sorcery",
  "Land",
  "Other",
];

const NO_KEYWORD = "none";

export type StackGroup = { key: string; name: string; cards: AnalysedCard[]; keyword?: KeywordDef };

/** Sum of qty over a list of cards. */
export function qtyOf(cards: AnalysedCard[]): number {
  return cards.reduce((n, c) => n + c.qty, 0);
}

/** Stacks by mana value: commander first, then 0-5, 6+ and lands last. Empty stacks are left out. */
export function groupByManaValue(cards: AnalysedCard[]): StackGroup[] {
  const keyOf = (c: AnalysedCard): string => {
    if (c.group === "Commander") return "Commander";
    if (c.group === "Land") return "Lands";
    return c.cmc >= 6 ? "6+ mana" : `${Math.floor(c.cmc)} mana`;
  };
  const order = ["Commander", "0 mana", "1 mana", "2 mana", "3 mana", "4 mana", "5 mana", "6+ mana", "Lands"];
  return order
    .map((name) => ({ key: name, name, cards: cards.filter((c) => keyOf(c) === name) }))
    .filter((g) => g.cards.length > 0);
}

/** Type group name for a card; unknown groups fall into "Other". */
function typeGroupOf(card: AnalysedCard): string {
  return TYPE_ORDER.includes(card.group) ? card.group : "Other";
}

/** Stacks by type, in TYPE_ORDER, empty types left out. */
export function groupByType(cards: AnalysedCard[]): StackGroup[] {
  return TYPE_ORDER.map((name) => ({ key: name, name, cards: cards.filter((c) => typeGroupOf(c) === name) }))
    .filter((g) => g.cards.length > 0);
}

/** Position of a keyword in the rules order; unknown keywords sort after the known ones. */
function keywordRank(order: string[], id: string): number {
  const i = order.indexOf(id);
  return i === -1 ? order.length : i;
}

/**
 * Stacks by keyword: each card goes under the keyword of its first tag. Keywords follow the
 * rules order, and cards without a tag go in "No keyword" at the end.
 */
export function groupByKeyword(cards: AnalysedCard[], keywords: KeywordDef[]): StackGroup[] {
  const defs = new Map(keywords.map((k) => [k.id, k] as const));
  const buckets = new Map<string, AnalysedCard[]>();
  for (const card of cards) {
    const key = card.tags.length > 0 ? card.tags[0].keyword : NO_KEYWORD;
    buckets.set(key, [...(buckets.get(key) ?? []), card]);
  }
  const order = keywords.map((k) => k.id);
  const keys = [...buckets.keys()]
    .filter((k) => k !== NO_KEYWORD)
    .sort((a, b) => keywordRank(order, a) - keywordRank(order, b));
  const groups: StackGroup[] = keys.map((key) => ({
    key,
    name: defs.get(key)?.name ?? key,
    cards: buckets.get(key) ?? [],
    keyword: defs.get(key),
  }));
  const none = buckets.get(NO_KEYWORD);
  if (none) groups.push({ key: NO_KEYWORD, name: "No keyword", cards: none });
  return groups;
}

const NO_CATEGORY = "No category";

/** Stacks by the source site's own categories: each card under its first one, A to Z, the rest last. */
export function groupByCategory(cards: AnalysedCard[]): StackGroup[] {
  const buckets = new Map<string, AnalysedCard[]>();
  for (const card of cards) {
    const key = card.categories?.[0] ?? NO_CATEGORY;
    buckets.set(key, [...(buckets.get(key) ?? []), card]);
  }
  return [...buckets.keys()]
    .sort((a, b) => Number(a === NO_CATEGORY) - Number(b === NO_CATEGORY) || a.localeCompare(b))
    .map((name) => ({ key: name, name, cards: buckets.get(name) ?? [] }));
}

/** Stacks for the chosen grouping, each sorted by mana value and then name. */
export function stacksFor(mode: GroupMode, cards: AnalysedCard[], keywords: KeywordDef[]): StackGroup[] {
  const groups =
    mode === "type"
      ? groupByType(cards)
      : mode === "mv"
        ? groupByManaValue(cards)
        : mode === "category"
          ? groupByCategory(cards)
          : groupByKeyword(cards, keywords);
  return groups.map((g) => ({ ...g, cards: [...g.cards].sort((a, b) => a.cmc - b.cmc || a.name.localeCompare(b.name)) }));
}

/**
 * Deals stacks into columns: each goes to the column that is shortest so far, so short stacks fill the gaps
 * under each other. `heightOf` must not depend on whether a stack is collapsed, or stacks would jump around.
 */
export function intoColumns<T>(items: T[], count: number, heightOf: (item: T) => number): T[][] {
  const columns = Array.from({ length: Math.max(1, Math.min(count, items.length)) }, () => ({ h: 0, items: [] as T[] }));
  for (const item of items) {
    const shortest = columns.reduce((a, b) => (b.h < a.h ? b : a));
    shortest.items.push(item);
    shortest.h += heightOf(item);
  }
  return columns.map((c) => c.items);
}

/** Cards that count in stats and synergy: commander and main, never the maybeboard. */
export function deckCards(cards: AnalysedCard[]): AnalysedCard[] {
  return cards.filter((c) => c.board !== "maybe");
}

/** Maybeboard and sideboard cards: listed apart from the deck, never counted. */
export function asideCards(cards: AnalysedCard[]): AnalysedCard[] {
  return cards.filter((c) => c.board === "maybe");
}

/** Cards by oracle id. A card that is both in the deck and set aside resolves to the deck copy. */
export function cardsById(cards: AnalysedCard[]): Map<string, AnalysedCard> {
  return new Map([...asideCards(cards), ...deckCards(cards)].map((c) => [c.oracle_id, c] as const));
}

/** Non-land deck cards (commander and main). */
export function nonlandDeckCards(cards: AnalysedCard[]): AnalysedCard[] {
  return deckCards(cards).filter((c) => c.group !== "Land");
}

/** Average synergy score of the non-land deck cards, weighted by qty, rounded to a whole number. */
export function averageSynergy(cards: AnalysedCard[]): number {
  const list = nonlandDeckCards(cards);
  const total = qtyOf(list);
  if (total === 0) return 0;
  const weighted = list.reduce((n, c) => n + c.score * c.qty, 0);
  return Math.round(weighted / total);
}

/** Number of non-land deck cards linked to at least one other card (qty weighted). */
export function engineCardCount(cards: AnalysedCard[]): number {
  return qtyOf(nonlandDeckCards(cards).filter((c) => c.links > 0));
}

/** Curve bar label: 0 to 6, then "7+". */
export function curveLabel(mv: number): string {
  return mv >= 7 ? "7+" : String(mv);
}

/** Title for a curve bar, e.g. "3 mana: 12 cards". */
export function curveTitle(mv: number, count: number): string {
  return `${curveLabel(mv)} mana: ${count} ${count === 1 ? "card" : "cards"}`;
}

/** Bar height in px for a curve count, scaled to the tallest bar. Zero stays zero. */
export function curveBarHeight(count: number, max: number): number {
  if (count === 0 || max === 0) return 0;
  return Math.max(3, Math.round((count / max) * 28));
}

/** The aim line under the bracket tile. */
export function aimLine(bracket: Bracket): { text: string; over: boolean } {
  if (bracket.target == null) return { text: "No target set", over: false };
  if (bracket.over_by > 0) return { text: `You aim for ${bracket.target} · ${bracket.over_by} over`, over: true };
  return { text: `Matches your aim of ${bracket.target}`, over: false };
}

/** Number of edges this card has per keyword, most first. */
export function linkCounts(oracleId: string, edges: SynergyEdge[]): { keyword: string; count: number }[] {
  const counts = new Map<string, number>();
  const bump = (keyword: string) => counts.set(keyword, (counts.get(keyword) ?? 0) + 1);
  for (const e of edges) {
    if (e.a === oracleId) bump(e.keyword_a);
    if (e.b === oracleId) bump(e.keyword_b);
  }
  return [...counts]
    .map(([keyword, count]) => ({ keyword, count }))
    .sort((x, y) => y.count - x.count || x.keyword.localeCompare(y.keyword));
}

/** The linked cards with the highest synergy scores, up to `limit`. */
export function strongestPartners(
  oracleId: string,
  edges: SynergyEdge[],
  byId: Map<string, AnalysedCard>,
  limit = 5,
): { card: AnalysedCard; strength?: number; combo: boolean }[] {
  // Strongest pair first; analyses from before pair strengths fall back to the partner's synergy score.
  const pairs = new Map<string, { strength?: number; combo: boolean }>();
  for (const e of edges) {
    const other = e.a === oracleId ? e.b : e.b === oracleId ? e.a : null;
    if (!other || other === oracleId) continue;
    const have = pairs.get(other) ?? { combo: false };
    if (e.strength != null) have.strength = Math.max(have.strength ?? 0, e.strength);
    if (e.combo) have.combo = true;
    pairs.set(other, have);
  }
  const out: { card: AnalysedCard; strength?: number; combo: boolean }[] = [];
  pairs.forEach((p, id) => {
    const card = byId.get(id);
    if (card) out.push({ card, ...p });
  });
  return out
    .sort(
      (x, y) =>
        (y.strength ?? -1) - (x.strength ?? -1) || y.card.score - x.card.score || x.card.name.localeCompare(y.card.name),
    )
    .slice(0, limit);
}

function ruleFloor(rules: BracketRule[], id: string): number | null {
  return rules.find((r) => r.id === id)?.floor ?? null;
}

/** Lines explaining a card's bracket badges, using the floors the rules give. */
export function bracketReasons(card: AnalysedCard, rules: BracketRule[]): string[] {
  const reasons: string[] = [];
  if (card.badges.includes("GC")) {
    const floor = ruleFloor(rules, "game_changers");
    reasons.push(
      floor ? `Game Changer: counts toward the rule that raises the deck to Bracket ${floor}.` : "Game Changer: counts toward the Game Changers rule.",
    );
  }
  if (card.badges.includes("COMBO")) {
    const floor = ruleFloor(rules, "two_card_combos");
    reasons.push(floor ? `Part of a two-card combo: puts the deck in Bracket ${floor}.` : "Part of a two-card combo.");
  }
  if (card.badges.includes("MLD")) {
    const floor = ruleFloor(rules, "mass_land_denial");
    reasons.push(floor ? `Mass land denial: puts the deck in Bracket ${floor}.` : "Mass land denial.");
  }
  if (card.badges.includes("XT")) {
    reasons.push("Extra turn: counts toward the extra turns rule.");
  }
  return reasons;
}

/** "win power and speed": the names of the two highest sub-scores, lower-case. */
export function powerDrivers(power: Power): string {
  const ranked = [...power.subscores].sort((a, b) => b.value - a.value || b.value * b.weight - a.value * a.weight);
  return ranked
    .slice(0, 2)
    .map((s) => s.name.toLowerCase())
    .join(" and ");
}

/** Health check status word: pass, warn (Check) or fail. */
export function healthWord(status: string): string {
  if (status === "pass") return "Pass";
  if (status === "warn") return "Check";
  return "Fail";
}

export function healthTone(status: string): Tone {
  if (status === "pass") return "ok";
  if (status === "warn") return "warn";
  return "bad";
}

/** Bracket rule status word and tone: Clear, Raises to B<floor>, or Not legal. */
export function ruleStatus(rule: BracketRule): { word: string; tone: Tone } {
  if (rule.status === "clear") return { word: "Clear", tone: "ok" };
  if (rule.status === "raises") {
    return { word: rule.floor ? `Raises to B${rule.floor}` : "Raises", tone: "warn" };
  }
  return { word: "Not legal", tone: "bad" };
}
