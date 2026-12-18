"use client";
/**
 * Shared React Flow canvas for the Synergy views: dark theme, dotted background, zoom controls, minimap,
 * smooth node movement, and fit-to-view when the graph changes. Owned by step 0; agents use it, never edit it.
 *
 *   <GraphCanvas nodes={nodes} edges={edges} nodeTypes={nodeTypes} ariaLabel="Keyword map" height={640}
 *                onNodeClick={(_, node) => select(node.id)} fitKey={selectedId} />
 *
 * - Nodes and edges are plain React Flow objects (see @xyflow/react types). Read-only: nodes can't be dragged
 *   into new positions that are saved anywhere, and nothing can be connected or deleted.
 * - Live force physics (useForcePhysics): nodes settle in with a spring, push apart so they don't overlap, and
 *   pull their neighbours along when dragged. Reduced motion settles them instantly.
 * - `fitKey`: when it changes, the view re-fits to the nodes (with a short animation).
 * - `minimapColor(node)`: colour for a node in the minimap; defaults to node.data.color.
 */
import "@xyflow/react/dist/style.css";
import "./graph.css";

import { useEffect } from "react";
import { CameraFocus } from "./CameraFocus";
import { rippleEdgeTypes } from "./Ripple";
import { useForcePhysics } from "./useForcePhysics";
import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type EdgeTypes,
  type Node,
  type NodeMouseHandler,
  type NodeTypes,
} from "@xyflow/react";

type Props = {
  nodes: Node[];
  edges: Edge[];
  nodeTypes?: NodeTypes;
  edgeTypes?: EdgeTypes;
  ariaLabel: string;
  height?: number | string;
  onNodeClick?: NodeMouseHandler;
  onPaneClick?: () => void;
  fitKey?: string | number;
  minimap?: boolean;
  minimapColor?: (node: Node) => string;
  /** A node the camera eases over to; when unset again, the view fits the whole graph. */
  focusId?: string;
};

function prefersReducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** Re-fits once the live layout has settled, so nodes pushed apart by the physics stay in view. */
export function FitOnSettle({ settled }: { settled: number }) {
  const flow = useReactFlow();
  useEffect(() => {
    if (!settled) return;
    void flow.fitView({ padding: 0.12, duration: prefersReducedMotion() ? 0 : 600 });
  }, [settled, flow]);
  return null;
}

function FitOnChange({ fitKey }: { fitKey?: string | number }) {
  const flow = useReactFlow();
  useEffect(() => {
    const t = setTimeout(() => flow.fitView({ padding: 0.15, duration: prefersReducedMotion() ? 0 : 500 }), 30);
    return () => clearTimeout(t);
  }, [fitKey, flow]);
  return null;
}

export function GraphCanvas({
  nodes,
  edges,
  nodeTypes,
  edgeTypes,
  ariaLabel,
  height = 640,
  onNodeClick,
  onPaneClick,
  fitKey,
  minimap = true,
  minimapColor,
  focusId,
}: Props) {
  const physics = useForcePhysics(nodes, edges);
  return (
    <div className="graph-canvas is-live" style={{ height }} role="figure" aria-label={ariaLabel}>
      <ReactFlowProvider>
        <ReactFlow
          nodes={physics.nodes}
          onNodesChange={physics.onNodesChange}
          onNodeDragStop={physics.onNodeDragStop}
          edges={edges}
          nodeTypes={nodeTypes}
          edgeTypes={edgeTypes ?? rippleEdgeTypes}
          forceColorMode="dark"
          fitView
          fitViewOptions={{ padding: 0.15 }}
          minZoom={0.2}
          maxZoom={2.5}
          nodesDraggable
          nodesConnectable={false}
          elementsSelectable
          edgesFocusable={false}
          deleteKeyCode={null}
          onNodeClick={onNodeClick}
          onPaneClick={onPaneClick}
          proOptions={{ hideAttribution: false }}
        >
          <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} color="var(--border)" />
          <Controls showInteractive={false} position="bottom-left" />
          {minimap ? (
            <MiniMap
              pannable
              zoomable
              position="bottom-right"
              nodeColor={(n) => (minimapColor ? minimapColor(n) : ((n.data as { color?: string })?.color ?? "#8E94A2"))}
              maskColor="rgba(17, 19, 24, 0.7)"
              style={{ background: "var(--bg-header)" }}
            />
          ) : null}
          <FitOnChange fitKey={fitKey} />
          <CameraFocus nodeId={focusId} />
          <FitOnSettle settled={physics.settled} />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );
}
