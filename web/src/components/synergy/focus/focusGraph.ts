/**
 * Builds the React Flow nodes and edges for the Focus canvas: the centre card, its linked cards on a ring grouped
 * by the keyword that links them (one arc per keyword), and a label for each arc.
 */
import type { Edge, Node } from "@xyflow/react";
import type { AnalysedCard, FocusGraph } from "@/api/client";
import { keywordOf, type SynergyModel } from "../model";
import { artOf } from "../themes/themeGraph";

/** Layout space in px. The canvas fits the view to the nodes, so this only sets the spacing. */
export const FOCUS_LAYOUT = { width: 1000, height: 720, cx: 500, cy: 360, ringRadius: 300, labelRadius: 175 };
export const CENTRE_SIZE = { width: 200, height: 150 };
export const RING_SIZE = { width: 200, height: 44 };

export type Point = { x: number; y: number };
export type RingNode = { id: string; name: string; score: number; art?: string; point: Point; right: boolean };
export type RingGroup = { keyword: string; name: string; color: string; label: Point; nodes: RingNode[] };

export type CentreData = {
  name: string;
  art?: string;
  score: number;
  links: number;
  rank: number;
  rankOf: number;
  group: string;
};
export type CardData = {
  name: string;
  art?: string;
  score: number;
  color: string;
  right: boolean;
  leaving?: boolean;
  onSelect: () => void;
};
export type GroupData = {
  keyword: string;
  name: string;
  color: string;
  count: number;
  on: boolean;
  leaving?: boolean;
  onPick: () => void;
};

/**
 * Lays the centre's partners out in arcs, one per linked-through keyword, with a gap between arcs. A node belongs to
 * the first group that lists it. Groups and nodes keep the API's order, so the picture is the same every time.
 */
export function focusRing(graph: FocusGraph, model: SynergyModel): RingGroup[] {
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
          return { id, name: n.name, score: n.score };
        })
        .sort((a, b) => b.score - a.score || a.name.localeCompare(b.name)),
    }))
    .filter((g) => g.nodes.length > 0);

  const total = groups.reduce((sum, g) => sum + g.nodes.length, 0);
  if (total === 0) return [];
  const gap = groups.length > 1 ? 0.09 : 0;
  const per = (2 * Math.PI - gap * groups.length) / total;
  let start = -Math.PI / 2;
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
        art: card ? artOf(card) : undefined,
        point: polar(angle, FOCUS_LAYOUT.ringRadius),
        right: Math.cos(angle) >= 0,
      };
    });
    start += span + gap;
    return { keyword: g.keyword, name: def.name, color: def.color, label, nodes };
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
    name: centre.name,
    art: artOf(centre),
    score: centre.score,
    links: centre.links,
    rank,
    rankOf: model.synergy.length,
    group: centre.group,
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

  for (const g of groups) {
    const on = selectedKeyword === g.keyword;
    const labelWidth = g.name.length * 7.5 + 64;
    const groupData: GroupData = {
      keyword: g.keyword,
      name: g.name,
      color: g.color,
      count: g.nodes.length,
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
        name: n.name,
        art: n.art,
        score: n.score,
        color: g.color,
        right: n.right,
        onSelect: () => onCard(n.id),
      };
      nodes.push({
        id: `card:${n.id}`,
        type: "card",
        position: { x: n.point.x - RING_SIZE.width / 2, y: n.point.y - RING_SIZE.height / 2 },
        width: RING_SIZE.width,
        height: RING_SIZE.height,
        draggable: false,
        data: data as unknown as Record<string, unknown>,
      });
      edges.push({
        id: `e:${g.keyword}:${n.id}`,
        source: "centre",
        target: `card:${n.id}`,
        type: "default",
        selectable: false,
        style: { stroke: g.color, strokeWidth: 2, opacity: 0.7 },
      });
    }
  }
  return { nodes, edges };
}
