/**
 * Deterministic force layout for the Synergy graphs (d3-force, run synchronously, no animation frames).
 * Owned by step 0; agents use it, never edit it.
 *
 *   const pos = forceLayout(
 *     [{ id: "sac_outlet", radius: 40 }, { id: "dies_trigger", radius: 30 }],
 *     [{ source: "sac_outlet", target: "dies_trigger", strength: 0.6 }],
 *     { width: 1200, height: 800 },
 *   );
 *   pos.get("sac_outlet") // { x, y } = the node's CENTRE
 *
 * Same input -> same output (fixed seed), so the picture does not jump between renders.
 */
import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";

export type LayoutNode = {
  id: string;
  radius: number; // collision radius in px (half the node's larger side, plus a margin)
  fx?: number; // fixed x (pins the node), optional
  fy?: number;
  group?: string; // nodes with the same group are pulled together when groupPull > 0
};
export type LayoutLink = { source: string; target: string; strength?: number; distance?: number };
export type LayoutOptions = {
  width: number;
  height: number;
  ticks?: number; // default 300
  charge?: number; // many-body strength, default -400 (more negative = more spread)
  linkDistance?: number; // default 140
  groupPull?: number; // 0..1, default 0
};

type SimNode = SimulationNodeDatum & LayoutNode;

/** Small seeded random so d3's initial jitter is the same every time. */
function seeded(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

export function forceLayout(
  nodes: LayoutNode[],
  links: LayoutLink[],
  opts: LayoutOptions,
): Map<string, { x: number; y: number }> {
  const { width, height, ticks = 300, charge = -400, linkDistance = 140, groupPull = 0 } = opts;
  const rand = seeded(42);
  // Start on a circle in input order, so the result depends only on the input.
  const simNodes: SimNode[] = nodes.map((n, i) => {
    const a = (2 * Math.PI * i) / Math.max(1, nodes.length);
    const r = Math.min(width, height) * 0.35;
    return { ...n, x: width / 2 + r * Math.cos(a), y: height / 2 + r * Math.sin(a) };
  });
  const ids = new Set(simNodes.map((n) => n.id));
  const simLinks: (SimulationLinkDatum<SimNode> & LayoutLink)[] = links
    .filter((l) => ids.has(l.source) && ids.has(l.target))
    .map((l) => ({ ...l }));

  const sim = forceSimulation<SimNode>(simNodes)
    .randomSource(rand)
    .force(
      "link",
      forceLink<SimNode, SimulationLinkDatum<SimNode> & LayoutLink>(simLinks)
        .id((d) => d.id)
        .distance((l) => l.distance ?? linkDistance)
        .strength((l) => l.strength ?? 0.3),
    )
    .force("charge", forceManyBody<SimNode>().strength(charge))
    .force("collide", forceCollide<SimNode>().radius((d) => d.radius).strength(1))
    .force("center", forceCenter(width / 2, height / 2))
    .force("x", forceX<SimNode>(width / 2).strength(0.04))
    .force("y", forceY<SimNode>(height / 2).strength(0.06))
    .stop();

  if (groupPull > 0) {
    // Pull nodes of a group towards that group's running centre.
    sim.force("group", (alpha: number) => {
      const centres = new Map<string, { x: number; y: number; n: number }>();
      for (const n of simNodes) {
        if (!n.group) continue;
        const c = centres.get(n.group) ?? { x: 0, y: 0, n: 0 };
        c.x += n.x ?? 0;
        c.y += n.y ?? 0;
        c.n += 1;
        centres.set(n.group, c);
      }
      for (const n of simNodes) {
        if (!n.group) continue;
        const c = centres.get(n.group)!;
        n.vx = (n.vx ?? 0) + ((c.x / c.n - (n.x ?? 0)) * groupPull * alpha);
        n.vy = (n.vy ?? 0) + ((c.y / c.n - (n.y ?? 0)) * groupPull * alpha);
      }
    });
  }

  for (let i = 0; i < ticks; i++) sim.tick();
  const out = new Map<string, { x: number; y: number }>();
  for (const n of simNodes) out.set(n.id, { x: n.x ?? 0, y: n.y ?? 0 });
  return out;
}

/** Evenly spaced points on a circle (for radial layouts such as the Focus ring). */
export function ringPositions(count: number, radius: number, cx = 0, cy = 0, startAngle = -Math.PI / 2) {
  return Array.from({ length: count }, (_, i) => {
    const a = startAngle + (2 * Math.PI * i) / Math.max(1, count);
    return { x: cx + radius * Math.cos(a), y: cy + radius * Math.sin(a) };
  });
}
