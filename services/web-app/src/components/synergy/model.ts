/**
 * Derived data for the Synergy workspace, computed once from the deck's analysis.
 * Everything shown here comes from the API; nothing is invented.
 */
import type { AnalysedCard, DeckAnalysis, KeywordDef, KeywordMap, Themes } from "@/api/client";
import { cardsById } from "@/components/deck/model";
import { NEUTRAL_COLOUR } from "@/components/graph/tokens";

export type KeywordStat = KeywordMap["keywords"][number];
export type KeywordPair = KeywordMap["pairs"][number];
export type Theme = Themes["themes"][number];

/** Colour for a keyword id that the analysis doesn't define. */
const FALLBACK_COLOUR = NEUTRAL_COLOUR;

export type SynergyModel = {
  analysis: DeckAnalysis;
  /** Every card in the analysis: commander, main and maybe. */
  cardById: Map<string, AnalysedCard>;
  /** Commander and main cards that aren't lands, best score first. These take part in synergy. */
  synergy: AnalysedCard[];
  keywordById: Map<string, KeywordDef>;
  /** Keywords that are in at least one rule, in the order the analysis gives them. */
  mapKeywords: KeywordStat[];
  statById: Map<string, KeywordStat>;
  pairs: KeywordPair[];
  maxWeight: number;
  /** Synergy cards with at least one link. */
  linkedCount: number;
  /** Distinct unordered card pairs in the synergy edges. */
  pairCount: number;
};

export function buildModel(analysis: DeckAnalysis): SynergyModel {
  const cardById = cardsById(analysis.cards);
  const synergy = analysis.cards
    .filter((c) => c.board !== "maybe" && c.group !== "Land")
    .sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
  const keywords = analysis.keyword_map.keywords;
  const pairs = analysis.keyword_map.pairs;
  const pairKeys = new Set(analysis.edges.map((e) => (e.a < e.b ? `${e.a}|${e.b}` : `${e.b}|${e.a}`)));
  return {
    analysis,
    cardById,
    synergy,
    keywordById: new Map(analysis.keywords.map((k) => [k.id, k])),
    mapKeywords: keywords.filter((k) => k.in_rule),
    statById: new Map(keywords.map((k) => [k.keyword, k])),
    pairs,
    maxWeight: Math.max(1, ...pairs.map((p) => p.weight)),
    linkedCount: synergy.filter((c) => c.links > 0).length,
    pairCount: pairKeys.size,
  };
}

/** A keyword's definition for display. Unknown ids get a plain grey placeholder. */
export function keywordOf(model: SynergyModel, id: string): KeywordDef {
  return (
    model.keywordById.get(id) ?? {
      id,
      name: id,
      abbr: id.slice(0, 2).toUpperCase(),
      color: FALLBACK_COLOUR,
      engine: false,
      definition: "",
    }
  );
}

/** The keyword with the most cards among those in a rule. Used when the URL names none. */
export function defaultKeyword(model: SynergyModel): string {
  const best = [...model.mapKeywords].sort((a, b) => b.count - a.count)[0];
  return best?.keyword ?? model.analysis.keywords[0]?.id ?? "";
}

/** The synergy card with the best score. Used when the URL names none. */
export function defaultCard(model: SynergyModel): string {
  return model.synergy[0]?.oracle_id ?? model.analysis.cards[0]?.oracle_id ?? "";
}

/** Same rule as the API: 1 + the number of synergy cards with more links. */
export function rankOf(model: SynergyModel, card: AnalysedCard): number {
  return 1 + model.synergy.filter((c) => c.links > card.links).length;
}

/** Links counted toward a card's strength on one side of a balance row. */
const TOP_LINKS = 5;

/**
 * How strongly each card of `ids` links to the cards of `others`, 0 to 100: the average of its strongest links, up to
 * five. Empty when there is no other card to link to, or for an old stored result without strengths.
 */
export function linkStrengths(model: SynergyModel, ids: string[], others: string[]): Map<string, number> {
  if (!model.analysis.edges.some((e) => e.strength != null)) return new Map();
  const mine = new Set(ids);
  const other = new Set(others);
  const best = new Map<string, Map<string, number>>();
  const note = (a: string, b: string, strength: number) => {
    if (!mine.has(a) || !other.has(b)) return;
    const links = best.get(a) ?? new Map<string, number>();
    links.set(b, Math.max(strength, links.get(b) ?? 0));
    best.set(a, links);
  };
  for (const e of model.analysis.edges) {
    note(e.a, e.b, e.strength ?? 0);
    note(e.b, e.a, e.strength ?? 0);
  }
  const out = new Map<string, number>();
  for (const id of ids) {
    const count = Math.min(TOP_LINKS, others.filter((o) => o !== id).length);
    if (!count) continue;
    const top = [...(best.get(id)?.values() ?? [])].sort((a, b) => b - a).slice(0, TOP_LINKS);
    out.set(id, Math.round(top.reduce((sum, x) => sum + x, 0) / count));
  }
  return out;
}
