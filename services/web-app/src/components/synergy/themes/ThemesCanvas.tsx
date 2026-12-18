"use client";
/**
 * The Themes canvas. Same look as the shared GraphCanvas, but the camera eases to the picked card, and fits the whole
 * graph again when the theme changes (the selected theme stands out by fading everything else).
 */
import "@xyflow/react/dist/style.css";
import "@/components/graph/graph.css";

import { CameraFocus } from "@/components/graph/CameraFocus";
import { rippleEdgeTypes } from "@/components/graph/Ripple";
import {
  Background,
  BackgroundVariant,
  Controls,
  ReactFlow,
  ReactFlowProvider,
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
  /** Extra lines that are drawn but don't pull on the layout. */
  links: Edge[];
  ariaLabel: string;
  /** The picked card's node: the camera eases over to it. */
  focusId?: string;
  /** When it changes with nothing picked, the whole graph is fitted again. */
  fitKey: string;
  onPaneClick: () => void;
};

export function ThemesCanvas({ nodes, edges, links, ariaLabel, focusId, fitKey, onPaneClick }: Props) {
  const physics = useForcePhysics(nodes, edges, { padding: 6 });
  return (
    <div className={`graph-canvas is-live ${styles.canvas}`} role="figure" aria-label={ariaLabel}>
      <ReactFlowProvider>
        <ReactFlow
          nodes={physics.nodes}
          onNodesChange={physics.onNodesChange}
          onNodeDragStop={physics.onNodeDragStop}
          edges={[...edges, ...links]}
          edgeTypes={rippleEdgeTypes}
          onPaneClick={onPaneClick}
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
          <CameraFocus nodeId={focusId} fitKey={fitKey} />
          {/* A late fit after the nodes settle would pull the camera off the picked card. */}
          <FitOnSettle settled={focusId ? 0 : physics.settled} />
        </ReactFlow>
      </ReactFlowProvider>
    </div>
  );
}
