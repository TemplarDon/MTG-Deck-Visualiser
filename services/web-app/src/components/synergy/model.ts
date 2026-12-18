/**
 * Derived data for the Synergy workspace, computed once from the deck's analysis.
 * Everything shown here comes from the API; nothing is invented.
 */
import type { AnalysedCard, DeckAnalysis, KeywordDef, KeywordMap, Themes } from "@/api/client";
import { cardsById } from "@/components/deck/model";

export type KeywordStat = KeywordMap["keywords"][number];
export type KeywordPair = KeywordMap["pairs"][number];
export type Theme = Themes["themes"][number];

/** Colour for a keyword id that the analysis doesn't define. */
const FALLBACK_COLOUR = "#8E94A2";

export type SynergyModel = {
  analysis: DeckAnalysis;
  /** Every card in the analysis: commander, main and maybe. */
  cardById: Map<string, AnalysedCard>;
  /** Commander and main cards that aren't lands, best score first. These take part in synergy. */
  synergy: AnalysedCard[];
  keywordById: Map<string, KeywordDef>;
  /** Keywords that are in at least one rule, in the order the analysis gives them. */
  mapKeywords: KeywordStat[];
  /** Keywords in no rule yet. */
  looseKeywords: KeywordStat[];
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
    looseKeywords: keywords.filter((k) => !k.in_rule),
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

/** Engine keywords on a card (from its tags), without `except`, one per keyword. */
export function otherEngineKeywords(model: SynergyModel, card: AnalysedCard, except: string): KeywordDef[] {
  const ids = [...new Set(card.tags.map((t) => t.keyword))];
  return ids
    .filter((id) => id !== except && model.keywordById.get(id)?.engine)
    .map((id) => keywordOf(model, id));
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

/** Cards for a keyword id from the keyword map, best score first. */
export function cardsForKeyword(model: SynergyModel, keyword: string): AnalysedCard[] {
  const ids = new Set(model.statById.get(keyword)?.oracle_ids ?? []);
  return model.synergy.filter((c) => ids.has(c.oracle_id));
}

/** Pairs that involve a keyword, strongest first, with their index in the pairs list. */
export function pairsFor(model: SynergyModel, keyword: string): { index: number; pair: KeywordPair; partner: string }[] {
  return model.pairs
    .map((pair, index) => ({ index, pair, partner: pair.a === keyword ? pair.b : pair.a }))
    .filter((x) => x.pair.a === keyword || x.pair.b === keyword)
    .sort((x, y) => y.pair.weight - x.pair.weight);
}
