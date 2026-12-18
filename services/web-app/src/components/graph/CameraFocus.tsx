"use client";
/**
 * Eases the camera over to the focused node, and back out to the whole graph when the focus is dropped or `fitKey`
 * changes. Place it inside <ReactFlow>.
 */
import { useReactFlow } from "@xyflow/react";
import { useEffect, useRef } from "react";
import { reducedMotion } from "./motion";

export function CameraFocus({ nodeId, fitKey }: { nodeId?: string; fitKey?: string }) {
  const flow = useReactFlow();
  const last = useRef({ nodeId, fitKey, first: true });
  useEffect(() => {
    const before = last.current;
    last.current = { nodeId, fitKey, first: false };
    // The canvas fits everything on its first render; only a focus that is already there moves the camera.
    if (before.first && !nodeId) return;
    const t = setTimeout(() => {
      const duration = reducedMotion() ? 0 : 750;
      const node = nodeId ? flow.getNode(nodeId) : undefined;
      if (node) {
        const x = node.position.x + (node.measured?.width ?? node.width ?? 0) / 2;
        const y = node.position.y + (node.measured?.height ?? node.height ?? 0) / 2;
        const zoom = Math.min(1.1, Math.max(0.75, flow.getZoom()));
        void flow.setCenter(x, y, { zoom, duration });
      } else if (before.nodeId || before.fitKey !== fitKey) {
        void flow.fitView({ padding: 0.15, duration });
      }
    }, before.first ? 700 : 30);
    return () => clearTimeout(t);
  }, [nodeId, fitKey, flow]);
  return null;
}
