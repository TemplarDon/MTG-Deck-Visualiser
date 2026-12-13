"use client";
/**
 * The Themes canvas. Same look as the shared GraphCanvas, plus one thing that canvas cannot do: when the selected
 * theme changes, the view fits to that theme's nodes (not to the whole graph). Reduced motion gets an instant fit.
 */
import "@xyflow/react/dist/style.css";
import "@/components/graph/graph.css";

import { useEffect, useRef } from "react";
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type Node,
} from "@xyflow/react";
import styles from "./themes.module.css";
import { themeNodeTypes } from "./ThemeNodes";
import { useForcePhysics } from "@/components/graph/useForcePhysics";
import { FitOnSettle } from "@/components/graph/GraphCanvas";

type Props = {
  nodes: Node[];
  edges: Edge[];
  ariaLabel: string;
  /** Node ids to fit the view to when `fitKey` changes. */
  fitIds: string[];
  fitKey: string;
};

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Fits the view to the selected theme whenever `fitKey` changes. The first render is left to React Flow's own fit. */
function FitToTheme({ fitIds, fitKey }: { fitIds: string[]; fitKey: string }) {
  const flow = useReactFlow();
  const idsKey = fitIds.join(",");
  const first = useRef(true);
  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    const ids = idsKey ? idsKey.split(",") : [];
    const t = setTimeout(() => {
      // Keep the whole graph in view: zooming into one theme hid the other hubs and crowded the labels.
      // The selected theme stands out by fading everything else instead.
      void ids;
      void flow.fitView({ padding: 0.15, duration: prefersReducedMotion() ? 0 : 500 });
    }, 30);
    return () => clearTimeout(t);
  }, [fitKey, idsKey, flow]);
  return null;
}

export function ThemesCanvas({ nodes, edges, ariaLabel, fitIds, fitKey }: Props) {
  const physics = useForcePhysics(nodes, edges, { padding: 6 });
  return (
    <div className={`graph-canvas is-live ${styles.canvas}`} role="figure" aria-label={ariaLabel}>
      <ReactFlowProvider>
        <ReactFlow
          nodes={physics.nodes}
          onNodesChange={physics.onNodesChange}
          onNodeDragStop={physics.onNodeDragStop}
          edges={edges}
          nodeTypes={themeNodeTypes}
          forceColorMode="dark"
          fitView
          fitViewOptions={{ padding: 0.15 }}
          minZoom={0.2}
          maxZoom={2.5}
          nodesDraggable
          nodesConnectable={false}
          elementsSelectable={false}
          edgesFocusable={false}
          deleteKeyCode={null}
          proOptions={{ hideAttribution: false }}
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} color="var(--border)" />
          <Controls showInteractive={false} position="bottom-left" />
          <FitToTheme fitIds={fitIds} fitKey={fitKey} />
          <FitOnSettle settled={physics.settled} />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );
}
