/**
 * Turns the keyword map into React Flow nodes and edges: positions from the force layout, the highlight for
 * the selected keyword, and the faded items. Pure: the same model and selection give the same graph.
 */
import { forceLayout } from "@/components/graph/layout";
import { keywordOf, type SynergyModel } from "../model";
import { collisionRadius, countRange, edgeStrokeWidth, keywordSize, type KeywordSize } from "./geometry";
import type { KeywordNodeType, PairEdgeType } from "./types";
import { rippleDelay } from "@/components/graph/motion";
import { partnerNode } from "@/components/graph/Ripple";
import { isAiKeyword } from "@/components/ui/AiKeyword";

/** Frame the force layout works in. React Flow fits the result to the canvas afterwards. */
const FRAME = { width: 1000, height: 640 };

export type KeywordGraph = { nodes: KeywordNodeType[]; edges: PairEdgeType[] };

/** Keywords that share a card pair with `keyword`, the keyword itself included. */
function neighbourIds(model: SynergyModel, keyword: string): Set<string> {
  const ids = new Set<string>([keyword]);
  for (const p of model.pairs) {
    if (p.a === keyword) ids.add(p.b);
    if (p.b === keyword) ids.add(p.a);
  }
  return ids;
}

/** Centre of each in-rule keyword, from the force layout. */
function layoutCentres(model: SynergyModel, sizes: Map<string, KeywordSize>): Map<string, { x: number; y: number }> {
  const nodes = model.mapKeywords.map((k) => ({ id: k.keyword, radius: collisionRadius(sizes.get(k.keyword)!) }));
  const links = model.pairs.map((p) => ({
    source: p.a,
    target: p.b,
    strength: 0.15 + (0.5 * p.weight) / model.maxWeight,
  }));
  return forceLayout(nodes, links, { ...FRAME, charge: -700, linkDistance: 170 });
}

/**
 * The graph for the keyword map.
 * @param focus the highlighted keyword, or null for no highlight
 * @param pairIndex the pair whose panel is open, if any (its line is drawn darker)
 * @param onPair called with a pair's index when its line or label is chosen
 */
export function buildKeywordGraph(
  model: SynergyModel,
  focus: string | null,
  pairIndex: number | null,
  onPair: (pairIndex: number) => void,
): KeywordGraph {
  const stats = model.mapKeywords;
  const range = countRange(stats.map((k) => k.count));
  const sizes = new Map(stats.map((k) => [k.keyword, keywordSize(keywordOf(model, k.keyword).name, k.count, range)]));
  const centres = layoutCentres(model, sizes);
  const near = focus ? neighbourIds(model, focus) : null;
  const rank = new Map([...stats].sort((a, b) => b.count - a.count).map((k, i) => [k.keyword, i]));

  const nodes: KeywordNodeType[] = stats.map((k) => {
    const def = keywordOf(model, k.keyword);
    const size = sizes.get(k.keyword)!;
    const c = centres.get(k.keyword) ?? { x: FRAME.width / 2, y: FRAME.height / 2 };
    const faded = near !== null && !near.has(k.keyword);
    return {
      id: k.keyword,
      type: "keyword",
      position: { x: c.x - size.width / 2, y: c.y - size.height / 2 },
      ariaRole: "button",
      ariaLabel: `${def.name}, ${k.count} cards, ${def.engine ? "engine keyword" : "support keyword"}${isAiKeyword(def) ? ", AI-generated keyword" : ""}`,
      className: faded ? "is-faded" : undefined,
      data: {
        name: def.name,
        abbr: def.abbr,
        color: def.color,
        engine: def.engine,
        ai: isAiKeyword(def),
        count: k.count,
        width: size.width,
        scale: size.scale,
        cx: c.x,
        cy: c.y,
        order: rank.get(k.keyword) ?? 0,
        selected: focus === k.keyword,
      },
    };
  });

  const focusColour = focus ? keywordOf(model, focus).color : "";
  // The order the wave reaches the partners: heaviest pair first.
  const order = new Map(
    model.pairs
      .filter((p) => focus && p.a !== p.b && (p.a === focus || p.b === focus))
      .sort((a, b) => b.weight - a.weight)
      .map((p, i) => [p.a === focus ? p.b : p.a, rippleDelay(i)]),
  );
  const edges: PairEdgeType[] = [];
  model.pairs.forEach((p, i) => {
    if (!centres.has(p.a) || !centres.has(p.b)) return;
    const touches = focus !== null && (p.a === focus || p.b === focus);
    const faded = focus !== null && !touches && pairIndex !== i;
    edges.push({
      id: `pair-${i}`,
      type: "pair",
      source: p.a,
      target: p.b,
      focusable: false,
      animated: touches,
      className: faded ? "is-faded" : undefined,
      data: {
        pairIndex: i,
        weight: p.weight,
        label: `${keywordOf(model, p.a).name} and ${keywordOf(model, p.b).name}`,
        strokeWidth: edgeStrokeWidth(p.weight, model.maxWeight),
        color: focusColour,
        touches,
        ripple: touches
          ? {
              wave: focus!,
              from: p.a === focus ? "source" : "target",
              delay: order.get(p.a === focus ? p.b : p.a) ?? 0,
              strong: p.weight >= model.maxWeight * 0.6,
              color: focusColour,
            }
          : undefined,
        pairOpen: pairIndex === i,
        onOpen: onPair,
      },
    });
  });
  const lit = nodes.map((n) => {
    const delay = order.get(n.id);
    return delay === undefined ? n : (partnerNode(n, focusColour, delay) as KeywordNodeType);
  });
  return { nodes: lit, edges };
}
