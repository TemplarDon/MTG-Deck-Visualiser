/**
 * Plain geometry for the three Synergy views. Each view draws in its own SVG with fixed
 * coordinates, as in the mockup, so these functions return numbers and nothing else.
 */
import type { FocusGraph } from "@/api/client";

export type Point = { x: number; y: number };

/** Keyword map canvas (the mockup's 1000 x 800 board). */
export const MAP_SIZE = { width: 1000, height: 800 };
export const MAP_CENTRE: Point = { x: 500, y: 400 };
export const MAP_RADIUS = 290;

/** Themes canvas (the mockup's 1080 x 920 board). */
export const THEMES_SIZE = { width: 1080, height: 920 };
export const THEMES_CENTRE: Point = { x: 540, y: 460 };
export const THEMES_RADIUS = 290;

/** Focus canvas (the mockup's 1040 x 1000 board). */
export const FOCUS_SIZE = { width: 1040, height: 1000 };
export const FOCUS_CENTRE: Point = { x: 520, y: 500 };

/** Points on a circle, starting at the top and going clockwise, one per id. */
export function ringPositions(ids: string[], centre: Point, radius: number): Map<string, Point> {
  const out = new Map<string, Point>();
  ids.forEach((id, i) => {
    const a = -Math.PI / 2 + (i * 2 * Math.PI) / ids.length;
    out.set(id, { x: centre.x + radius * Math.cos(a), y: centre.y + radius * Math.sin(a) });
  });
  return out;
}

/** Circle radius for a keyword with `count` cards. */
export function mapNodeRadius(count: number): number {
  return 20 + 7.5 * Math.sqrt(count);
}

/** Stroke width for a pair line, from 2 to 16 px by weight. */
export function pairStrokeWidth(weight: number, maxWeight: number): number {
  return 2 + (14 * weight) / maxWeight;
}

export type RingNode = { id: string; name: string; score: number; point: Point; angle: number };
export type RingGroup = { keyword: string; hub: Point; nodes: RingNode[] };

/**
 * Lays the focus card's partners on a ring, one arc per linked-through keyword.
 * Each arc has a hub point between the centre and its nodes. A node belongs to the first group that lists it.
 */
export function focusRing(graph: FocusGraph): RingGroup[] {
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
    const hub = {
      x: FOCUS_CENTRE.x + 150 * Math.cos(mid),
      y: FOCUS_CENTRE.y + 150 * Math.sin(mid),
    };
    const nodes = g.nodes.map((n, k) => {
      const angle = start + (k + 0.5) * per;
      return {
        ...n,
        angle,
        point: { x: FOCUS_CENTRE.x + 285 * Math.cos(angle), y: FOCUS_CENTRE.y + 285 * Math.sin(angle) },
      };
    });
    start += span + gap;
    return { keyword: g.keyword, hub, nodes };
  });
}
