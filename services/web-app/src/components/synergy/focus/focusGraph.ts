/**
 * Builds the React Flow nodes and edges for the Focus canvas: the centre card, its linked cards on a ring grouped
 * by the keyword that links them (one arc per keyword), and a label for each arc.
 */
import { MarkerType, type Edge, type Node } from "@xyflow/react";
import type { AnalysedCard, FocusGraph } from "@/api/client";
import { keywordOf, type SynergyModel } from "../model";
import { artOf } from "../themes/themeGraph";
import { partnerStrengths, strengthLabel, strengthStroke } from "../strength";
import { isStrong, rippleDelay } from "@/components/graph/motion";
import { partnerNode, type RippleData } from "@/components/graph/Ripple";

/** Layout space in px. The canvas fits the view to the nodes, so this only sets the spacing. */
export const FOCUS_LAYOUT = { width: 1000, height: 720, cx: 500, cy: 360, ringRadius: 500, labelRadius: 175 };
export const CENTRE_SIZE = { width: 220, height: 186 };
// A linked card is its name on top and its art bubble below. Lines aim at the bubble's centre.
export const RING_SIZE = { width: 170, height: 92 };
export const RING_BUBBLE = 64;
export const RING_BUBBLE_CENTRE_Y = RING_SIZE.height - RING_BUBBLE / 2 - 2;

export type Point = { x: number; y: number };
/** A keyword chip: short code, colour and full name. */
export type KwChip = { id: string; abbr: string; color: string; name: string; role?: string };
export type RingNode = {
  id: string;
  name: string;
  score: number;
  /** Pair strength with the centre (0-100), when the analysis has one. */
  strength?: number;
  combo?: boolean;
  art?: string;
  point: Point;
  right: boolean;
  /** The partner's own keywords that pair with the centre's keyword for this group. */
  via: KwChip[];
};
/**
 * How the centre's keyword relates to the partners' keywords:
 * "out" = the centre enables them, "in" = the centre is their payoff, "both" = no single direction.
 */
export type Flow = "out" | "in" | "both";
export type RingGroup = {
  keyword: string;
  name: string;
  color: string;
  label: Point;
  nodes: RingNode[];
  flow: Flow;
  /** Names of the partners' keywords this group pairs with, most used first. */
  partnerKeywords: string[];
};

export function chipOf(model: SynergyModel, id: string, role?: string): KwChip {
  const def = keywordOf(model, id);
  return { id, abbr: def.abbr, color: def.color, name: def.name, role };
}

/** The centre's role for one of its keywords, as a flow direction. */
export function flowOf(card: AnalysedCard, keyword: string): Flow {
  const roles = new Set(card.tags.filter((t) => t.keyword === keyword).map((t) => t.role));
  if (roles.has("enabler") && !roles.has("payoff")) return "out";
  if (roles.has("payoff") && !roles.has("enabler")) return "in";
  return "both";
}

export const FLOW_ARROW: Record<Flow, string> = { out: "→", in: "←", both: "+" };

export type CentreData = {
  id: string;
  name: string;
  art?: string;
  score: number;
  links: number;
  rank: number;
  rankOf: number;
  group: string;
  /** The centre card's own keyword tags, one chip per keyword, with its role. */
  keywords: KwChip[];
};
export type CardData = {
  id: string;
  name: string;
  art?: string;
  score: number;
  color: string;
  right: boolean;
  via: KwChip[];
  /** e.g. "Artifact payoff ← Artifacts" */
  relation: string;
  leaving?: boolean;
  onSelect: () => void;
};
export type GroupData = {
  keyword: string;
  name: string;
  color: string;
  count: number;
  /** e.g. "← Artifacts, Artifact tokens": what the partners bring to this keyword. */
  relation: string;
  on: boolean;
  leaving?: boolean;
  onPick: () => void;
};

/**
 * Lays the centre's partners out in arcs, one per linked-through keyword, with a gap between arcs. A node belongs to
 * the first group that lists it. Groups and nodes keep the API's order, so the picture is the same every time.
 */
export function focusRing(graph: FocusGraph, model: SynergyModel): RingGroup[] {
  // For each centre keyword: partner id -> the partner's keywords that pair with it (from the API's edges).
  const pairs = new Map<string, Map<string, Map<string, number>>>();
  const centreId = graph.center;
  for (const e of graph.edges) {
    let mine: string, other: string, theirs: string;
    if (e.a === centreId) [mine, other, theirs] = [e.keyword_a, e.b, e.keyword_b];
    else if (e.b === centreId) [mine, other, theirs] = [e.keyword_b, e.a, e.keyword_a];
    else continue;
    const byPartner = pairs.get(mine) ?? new Map<string, Map<string, number>>();
    const kws = byPartner.get(other) ?? new Map<string, number>();
    kws.set(theirs, (kws.get(theirs) ?? 0) + 1);
    byPartner.set(other, kws);
    pairs.set(mine, byPartner);
  }
  const centreCard = model.cardById.get(centreId);
  const strengths = partnerStrengths(centreId, graph.edges);
  const byId = new Map(graph.nodes.filter((n) => n.depth > 0).map((n) => [n.oracle_id, n]));
  const seen = new Set<string>();
  const groups = graph.groups
    .map((g) => ({
      keyword: g.keyword,
      nodes: g.oracle_ids
        .filter((id) => byId.has(id) && !seen.has(id))
        .map((id) => {
          seen.add(id);
          const n = byId.get(id)!;
          const ps = strengths.get(id);
          return { id, name: n.name, score: n.score, strength: ps?.strength, combo: ps?.combo };
        })
        // Strongest partners first (when strengths exist), then by synergy score.
        .sort((a, b) => (b.strength ?? -1) - (a.strength ?? -1) || b.score - a.score || a.name.localeCompare(b.name)),
    }))
    .filter((g) => g.nodes.length > 0);

  const total = groups.reduce((sum, g) => sum + g.nodes.length, 0);
  if (total === 0) return [];
  const gap = groups.length > 1 ? 0.09 : 0;
  const per = (2 * Math.PI - gap * groups.length) / total;
  let start = -Math.PI / 2;
  // Busy cards (Osgir links to 56) get a bigger ring, and every other card steps outward, so labels don't collide.
  const radius = Math.max(FOCUS_LAYOUT.ringRadius, total * 8);
  const stagger = total > 24 ? 120 : 0;
  let placed = 0;
  return groups.map((g) => {
    const span = per * g.nodes.length;
    const mid = start + span / 2;
    const def = keywordOf(model, g.keyword);
    const label = polar(mid, FOCUS_LAYOUT.labelRadius);
    const nodes: RingNode[] = g.nodes.map((n, k) => {
      const angle = start + (k + 0.5) * per;
      const card = model.cardById.get(n.id) as AnalysedCard | undefined;
      return {
        id: n.id,
        name: n.name,
        score: n.score,
        strength: n.strength,
        combo: n.combo,
        art: card ? artOf(card) : undefined,
        point: polar(angle, radius + ((placed + k) % 2 ? stagger : 0)),
        right: Math.cos(angle) >= 0,
        via: [...(pairs.get(g.keyword)?.get(n.id)?.keys() ?? [])].map((k) => chipOf(model, k)),
      };
    });
    start += span + gap;
    placed += g.nodes.length;
    const counts = new Map<string, number>();
    for (const kws of pairs.get(g.keyword)?.values() ?? []) for (const k of kws.keys()) counts.set(k, (counts.get(k) ?? 0) + 1);
    const partnerKeywords = [...counts.entries()]
      .sort((a, b) => b[1] - a[1])
      .map(([k]) => keywordOf(model, k).name);
    const flow = centreCard ? flowOf(centreCard, g.keyword) : "both";
    return { keyword: g.keyword, name: def.name, color: def.color, label, nodes, flow, partnerKeywords };
  });
}

function polar(angle: number, radius: number): Point {
  return { x: FOCUS_LAYOUT.cx + radius * Math.cos(angle), y: FOCUS_LAYOUT.cy + radius * Math.sin(angle) };
}

export type FocusFlowInput = {
  model: SynergyModel;
  centre: AnalysedCard;
  /** Groups to draw (already filtered by the selected keyword). */
  groups: RingGroup[];
  /** All groups, so the labels and pills show the same counts whether or not one is selected. */
  selectedKeyword: string | null;
  /** True while the centre's links are loading: draws the centre alone. */
  loading: boolean;
  rank: number;
  onCard: (id: string) => void;
  onPick: (keyword: string) => void;
};

/** Nodes and edges for the Focus canvas. */
export function buildFocusFlow(input: FocusFlowInput): { nodes: Node[]; edges: Edge[] } {
  const { model, centre, groups, selectedKeyword, loading, rank, onCard, onPick } = input;
  const cx = FOCUS_LAYOUT.cx;
  const cy = FOCUS_LAYOUT.cy;

  const centreData: CentreData = {
    id: centre.oracle_id,
    name: centre.name,
    art: artOf(centre),
    score: centre.score,
    links: centre.links,
    rank,
    rankOf: model.synergy.length,
    group: centre.group,
    keywords: [...new Map(centre.tags.map((t) => [t.keyword, t])).values()].map((t) => {
      const roles = new Set(centre.tags.filter((x) => x.keyword === t.keyword).map((x) => x.role));
      return chipOf(model, t.keyword, roles.size > 1 ? "both" : t.role);
    }),
  };
  const nodes: Node[] = [
    {
      id: "centre",
      type: "centre",
      position: { x: cx - CENTRE_SIZE.width / 2, y: cy - CENTRE_SIZE.height / 2 },
      width: CENTRE_SIZE.width,
      height: CENTRE_SIZE.height,
      draggable: false,
      data: centreData as unknown as Record<string, unknown>,
    },
  ];
  const edges: Edge[] = [];
  if (loading) return { nodes, edges };

  let ripple = 0;
  for (const g of groups) {
    const on = selectedKeyword === g.keyword;
    const others = g.partnerKeywords.slice(0, 2).join(", ") + (g.partnerKeywords.length > 2 ? ` +${g.partnerKeywords.length - 2}` : "");
    const relation = others ? `${FLOW_ARROW[g.flow]} ${others}` : "";
    const labelWidth = (g.name.length + relation.length) * 7.2 + 72;
    const groupData: GroupData = {
      keyword: g.keyword,
      name: g.name,
      color: g.color,
      count: g.nodes.length,
      relation,
      on,
      onPick: () => onPick(g.keyword),
    };
    nodes.push({
      id: `group:${g.keyword}`,
      type: "group",
      position: { x: g.label.x - labelWidth / 2, y: g.label.y - 15 },
      width: labelWidth,
      height: 30,
      draggable: false,
      data: groupData as unknown as Record<string, unknown>,
    });
    for (const n of g.nodes) {
      const data: CardData = {
        id: n.id,
        name: n.name,
        art: n.art,
        score: n.score,
        color: g.color,
        right: n.right,
        via: n.via,
        relation:
          `${g.name} ${FLOW_ARROW[g.flow]} ${n.via.map((v) => v.name).join(", ")}` +
          (n.strength != null ? ` · ${strengthLabel({ strength: n.strength, combo: n.combo })}` : ""),
        onSelect: () => onCard(n.id),
      };
      const delay = rippleDelay(ripple++);
      nodes.push(partnerNode({
        id: `card:${n.id}`,
        type: "card",
        // Put the bubble (not the box) on the ring point, so the line meets the bubble.
        position: { x: n.point.x - RING_SIZE.width / 2, y: n.point.y - RING_BUBBLE_CENTRE_Y },
        width: RING_SIZE.width,
        height: RING_SIZE.height,
        draggable: false,
        data: data as unknown as Record<string, unknown>,
      }, g.color, delay));
      edges.push({
        id: `e:${g.keyword}:${n.id}`,
        source: "centre",
        target: `card:${n.id}`,
        type: "ripple",
        data: { wave: centre.oracle_id, from: "source", delay, strong: isStrong(n), color: g.color } satisfies RippleData,
        selectable: false,
        // Thicker, more solid lines for stronger pairs; weak pairs stay visible but faint.
        style: { stroke: g.color, strokeWidth: strengthStroke(n.strength).width, opacity: strengthStroke(n.strength).opacity },
        // Arrow at the payoff's end: the partner when the centre enables, the centre when it is the payoff.
        ...(g.flow === "out" ? { markerEnd: { type: MarkerType.ArrowClosed, color: g.color, width: 16, height: 16 } } : {}),
        ...(g.flow === "in" ? { markerStart: { type: MarkerType.ArrowClosed, color: g.color, width: 16, height: 16 } } : {}),
      });
    }
  }
  return { nodes, edges };
}
