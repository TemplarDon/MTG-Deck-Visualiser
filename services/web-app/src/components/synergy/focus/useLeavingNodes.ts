"use client";
/**
 * Keeps nodes that have just left the graph on screen for a moment, so they can fade out instead of vanishing.
 * A removed node is returned with `data.leaving` set and the `is-leaving` class, which stops it taking clicks.
 */
import { useEffect, useRef, useState } from "react";
import type { Node } from "@xyflow/react";

const LEAVE_MS = 350;

export function useLeavingNodes(nodes: Node[]): Node[] {
  const previous = useRef<Node[]>([]);
  const [ghosts, setGhosts] = useState<Node[]>([]);

  useEffect(() => {
    const now = new Set(nodes.map((n) => n.id));
    const gone = previous.current
      .filter((n) => !now.has(n.id))
      .map((n) => ({
        ...n,
        className: "is-leaving",
        data: { ...(n.data as Record<string, unknown>), leaving: true },
      }));
    previous.current = nodes;
    if (gone.length === 0) return;
    setGhosts((list) => [...list.filter((g) => !now.has(g.id) && !gone.some((x) => x.id === g.id)), ...gone]);
    // Each ghost leaves the list once its fade has finished. Nothing is cancelled here, so a later change cannot strand one.
    setTimeout(() => {
      setGhosts((list) => list.filter((g) => !gone.some((x) => x.id === g.id)));
    }, LEAVE_MS);
  }, [nodes]);

  // A node that came back is shown live, not as a ghost.
  const live = new Set(nodes.map((n) => n.id));
  return [...nodes, ...ghosts.filter((g) => !live.has(g.id))];
}
