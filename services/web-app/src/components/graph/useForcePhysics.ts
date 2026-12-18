"use client";
/**
 * Live force physics for a React Flow graph, in the style of react-force-graph: nodes settle into place with a
 * little spring, push apart so they never overlap, and pull their neighbours along when dragged.
 *
 * Each view still computes its own layout (rings, clusters, force layout). That position becomes the node's
 * "home": a gentle spring pulls the node towards it, so the designed picture is kept, while collision and a weak
 * repulsion space crowded nodes out. A dragged node gets a new home where it is dropped.
 *
 *   const physics = useForcePhysics(nodes, edges);
 *   <ReactFlow nodes={physics.nodes} onNodesChange={physics.onNodesChange} ... />
 *
 * Reduced motion: the simulation runs to the end at once, so nodes appear already settled and nothing moves.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type Simulation,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import { reducedMotion } from "./motion";
import { NodeChangeset, type Edge, type Node } from "@xyflow/react";

type SimNode = SimulationNodeDatum & {
  id: string;
  homeX: number; // centre the node is pulled towards
  homeY: number;
  w: number;
  h: number;
};
type SimLink = SimulationLinkDatum<SimNode> & { length: number };

export type PhysicsOptions = {
  /** Pull towards the home position, 0..1. Higher keeps the designed layout tighter. Default 0.08. */
  homePull?: number;
  /** Repulsion between nodes (negative). Default -60. */
  charge?: number;
  /** Extra space kept around each node, px. Default 10. */
  padding?: number;
};

const FALLBACK = 64;

function sizeOf(n: Node, known?: { w: number; h: number }) {
  const w = n.measured?.width ?? n.width ?? known?.w ?? FALLBACK;
  const h = n.measured?.height ?? n.height ?? known?.h ?? FALLBACK;
  return { w, h };
}

export function useForcePhysics(nodes: Node[], edges: Edge[], opts: PhysicsOptions = {}) {
  const { homePull = 0.08, charge = -60, padding = 10 } = opts;
  const [live, setLive] = useState<Node[]>(nodes);
  // Goes up once per layout, when the nodes have mostly settled, so the canvas can fit the view to where they ended up.
  const [settled, setSettled] = useState(0);
  const sim = useRef<Simulation<SimNode, SimLink> | null>(null);
  const simNodes = useRef(new Map<string, SimNode>());
  const sizes = useRef(new Map<string, { w: number; h: number }>());
  const latest = useRef(nodes);
  useLayoutEffect(() => {
    latest.current = nodes;
  }, [nodes]);

  // Restart the simulation only when the graph's shape changes, not when a node's look (faded, selected) does.
  const shape = useMemo(
    () =>
      nodes.map((n) => `${n.id}@${Math.round(n.position.x)},${Math.round(n.position.y)}`).join("|") +
      "#" +
      edges.map((e) => `${e.source}>${e.target}`).join("|"),
    [nodes, edges],
  );

  // Which input node each published node was made from, to reuse the ones that have not changed.
  const madeFrom = useRef(new WeakMap<Node, Node>());

  const publish = useCallback(() => {
    const map = simNodes.current;
    setLive((prev) => {
      const before = new Map(prev.map((p) => [p.id, p]));
      let changed = prev.length !== latest.current.length;
      const next = latest.current.map((n, i) => {
        const s = map.get(n.id);
        const pos = s ? { x: (s.x ?? s.homeX) - s.w / 2, y: (s.y ?? s.homeY) - s.h / 2 } : n.position;
        const old = before.get(n.id);
        // A node that moved under a quarter pixel keeps its object, so React Flow does not draw it again.
        const still =
          old &&
          madeFrom.current.get(old) === n &&
          Math.abs(old.position.x - pos.x) < 0.25 &&
          Math.abs(old.position.y - pos.y) < 0.25;
        const node = still ? old : { ...n, position: pos, measured: old?.measured ?? n.measured };
        madeFrom.current.set(node, n);
        if (node !== prev[i]) changed = true;
        return node;
      });
      return changed ? next : prev;
    });
  }, []);

  // Look-only changes (fading, selection) apply straight away at the current positions.
  useEffect(() => {
    publish();
  }, [nodes, publish]);

  useEffect(() => {
    const old = simNodes.current;
    const next = new Map<string, SimNode>();
    // New nodes start part of the way to the middle, so the spring carries them out and they settle gently.
    const count = Math.max(1, latest.current.length);
    const midX = latest.current.reduce((sum, n) => sum + n.position.x, 0) / count;
    const midY = latest.current.reduce((sum, n) => sum + n.position.y, 0) / count;
    for (const n of latest.current) {
      const { w, h } = sizeOf(n, sizes.current.get(n.id));
      const homeX = n.position.x + w / 2;
      const homeY = n.position.y + h / 2;
      const prev = old.get(n.id);
      // Known nodes move from where they are.
      const jitter = () => (Math.random() - 0.5) * 30;
      const still = reducedMotion();
      const startX = still ? homeX : homeX + (midX - n.position.x) * 0.15 + jitter();
      const startY = still ? homeY : homeY + (midY - n.position.y) * 0.15 + jitter();
      next.set(n.id, {
        id: n.id,
        homeX,
        homeY,
        w,
        h,
        x: prev?.x ?? startX,
        y: prev?.y ?? startY,
        vx: prev?.vx ?? 0,
        vy: prev?.vy ?? 0,
        fx: n.data && (n.data as { pinned?: boolean }).pinned ? homeX : undefined,
        fy: n.data && (n.data as { pinned?: boolean }).pinned ? homeY : undefined,
      });
    }
    simNodes.current = next;
    const list = [...next.values()];
    const links: SimLink[] = edges
      .filter((e) => next.has(e.source) && next.has(e.target) && e.source !== e.target)
      .map((e) => {
        const a = next.get(e.source)!;
        const b = next.get(e.target)!;
        return { source: e.source, target: e.target, length: Math.hypot(a.homeX - b.homeX, a.homeY - b.homeY) };
      });

    sim.current?.stop();
    const s = forceSimulation<SimNode, SimLink>(list)
      .alphaDecay(0.025)
      .velocityDecay(0.28)
      .force("homeX", forceX<SimNode>((d) => d.homeX).strength(homePull))
      .force("homeY", forceY<SimNode>((d) => d.homeY).strength(homePull))
      .force(
        "link",
        forceLink<SimNode, SimLink>(links)
          .id((d) => d.id)
          .distance((l) => l.length)
          .strength(0.04),
      )
      .force("charge", forceManyBody<SimNode>().strength(charge).distanceMax(220))
      .force("collide", forceCollide<SimNode>((d) => Math.max(d.w, d.h) / 2 + padding).strength(0.9));
    sim.current = s;

    if (reducedMotion()) {
      s.stop();
      for (let i = 0; i < 300; i++) s.tick();
      publish();
      requestAnimationFrame(() => setSettled((n) => n + 1));
    } else {
      let fitted = false;
      s.on("tick", () => {
        publish();
        if (!fitted && s.alpha() < 0.12) {
          fitted = true;
          setSettled((n) => n + 1);
        }
      });
      // A last small fit once it has fully stopped (only the first time, so a drag doesn't move the view).
      let ended = false;
      s.on("end", () => {
        if (ended) return;
        ended = true;
        setSettled((n) => n + 1);
      });
    }
    return () => {
      s.stop();
    };
    // `shape` stands for nodes and edges here; the options are fixed per view.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [shape, homePull, charge, padding, publish]);

  const onNodesChange = useCallback(
    (changeset: NodeChangeset) => {
      const changes = changeset.toArray();
      let resized = false;
      for (const c of changes) {
        if (c.type === "dimensions" && c.dimensions) {
          const s = simNodes.current.get(c.id);
          sizes.current.set(c.id, { w: c.dimensions.width, h: c.dimensions.height });
          if (s && (s.w !== c.dimensions.width || s.h !== c.dimensions.height)) {
            // Keep the top-left corner (what the view laid out) and re-centre home on the real size.
            s.homeX += (c.dimensions.width - s.w) / 2;
            s.homeY += (c.dimensions.height - s.h) / 2;
            s.x = (s.x ?? s.homeX) + (c.dimensions.width - s.w) / 2;
            s.y = (s.y ?? s.homeY) + (c.dimensions.height - s.h) / 2;
            s.w = c.dimensions.width;
            s.h = c.dimensions.height;
            resized = true;
          }
        }
        if (c.type === "position") {
          const s = simNodes.current.get(c.id);
          if (!s) continue;
          if (c.position) {
            const cx = c.position.x + s.w / 2;
            const cy = c.position.y + s.h / 2;
            s.x = cx;
            s.y = cy;
            s.fx = cx;
            s.fy = cy;
          }
          if (c.dragging) {
            sim.current?.alphaTarget(0.25).restart();
          } else {
            // Dropped: where it was let go becomes the node's new home.
            s.homeX = s.fx ?? s.x ?? s.homeX;
            s.homeY = s.fy ?? s.y ?? s.homeY;
            s.fx = undefined;
            s.fy = undefined;
            sim.current?.alphaTarget(0);
          }
        }
      }
      if (resized) {
        const s = sim.current;
        if (s) {
          s.force("collide", forceCollide<SimNode>((d) => Math.max(d.w, d.h) / 2 + padding).strength(0.9));
          if (!reducedMotion()) s.alpha(Math.max(s.alpha(), 0.3)).restart();
        }
      }
      const rest = changes.filter((c) => c.type !== "position");
      if (rest.length) setLive((prev) => new NodeChangeset(rest).applyTo(prev));
      if (changes.some((c) => c.type === "position")) publish();
    },
    [padding, publish],
  );

  // A drag that ends without a final position change (React Flow sends one, but be safe) still releases the node.
  const onNodeDragStop = useCallback((_: unknown, node: Node) => {
    const s = simNodes.current.get(node.id);
    if (s && s.fx != null) {
      s.homeX = s.fx;
      s.homeY = s.fy ?? s.homeY;
      s.fx = undefined;
      s.fy = undefined;
    }
    sim.current?.alphaTarget(0);
  }, []);

  return { nodes: live, onNodesChange, onNodeDragStop, settled };
}
