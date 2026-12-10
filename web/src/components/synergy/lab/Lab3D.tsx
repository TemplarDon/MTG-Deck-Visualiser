"use client";
/** 3D force graph (react-force-graph-3d, WebGL via three.js). Loaded only in the browser through LabView's dynamic import. */
import { useEffect, useMemo, useRef, useState } from "react";
import ForceGraph3D, { type ForceGraphMethods } from "react-force-graph-3d";
import type { LabGraph, LabLink, LabNode } from "./labGraph";

type Props = {
  graph: LabGraph;
  width: number;
  height: number;
  showDirection: boolean;
  selectedId?: string;
  onSelect: (node: LabNode) => void;
};

type GNode = LabNode & { x?: number; y?: number; z?: number };
type GLink = Omit<LabLink, "source" | "target"> & { source: string | GNode; target: string | GNode };

const idOf = (end: string | GNode) => (typeof end === "string" ? end : end.id);

export default function Lab3D({ graph, width, height, showDirection, selectedId, onSelect }: Props) {
  const ref = useRef<ForceGraphMethods<GNode, GLink> | undefined>(undefined);
  const [hover, setHover] = useState<string | null>(null);
  const data = useMemo(
    () => ({ nodes: graph.nodes.map((n) => ({ ...n })), links: graph.links.map((l) => ({ ...l })) as GLink[] }),
    [graph],
  );
  // Only hovering dims the rest; the selected node just gets a highlight ring/colour.
  const focus = hover;
  const neighbours = useMemo(() => {
    const set = new Set<string>();
    if (!focus) return set;
    set.add(focus);
    for (const l of graph.links) {
      if (l.source === focus) set.add(l.target);
      if (l.target === focus) set.add(l.source);
    }
    return set;
  }, [focus, graph]);

  useEffect(() => {
    const t = setTimeout(() => ref.current?.zoomToFit(600, 40), 1200);
    return () => clearTimeout(t);
  }, [graph]);

  const touches = (l: GLink) => !!focus && (idOf(l.source) === focus || idOf(l.target) === focus);

  return (
    <ForceGraph3D<GNode, GLink>
      ref={ref}
      graphData={data}
      width={width}
      height={height}
      backgroundColor="#1a1d24"
      nodeId="id"
      nodeVal={(n) => n.val}
      nodeRelSize={4}
      nodeOpacity={0.95}
      nodeColor={(n) => (focus && !neighbours.has(n.id) ? "#3a3f4b" : n.id === selectedId ? "#f7f5f0" : n.color)}
      nodeLabel={(n) => `<b>${n.name}</b><br/><span style="opacity:.75">${n.sub}</span>`}
      linkLabel={(l) => l.label}
      linkColor={(l) => (focus && !touches(l) ? "rgba(142,148,162,0.06)" : l.color)}
      linkOpacity={0.5}
      linkWidth={(l) => (touches(l) ? 1.2 : 0)}
      linkDirectionalArrowLength={(l) => (showDirection && l.directed ? 4 : 0)}
      linkDirectionalArrowRelPos={0.95}
      linkDirectionalParticles={(l) => (showDirection && l.directed ? 2 : 0)}
      linkDirectionalParticleSpeed={0.006}
      linkDirectionalParticleWidth={(l) => (touches(l) ? 2.5 : 1.5)}
      linkDirectionalParticleColor={(l) => l.color}
      cooldownTicks={160}
      onNodeHover={(n) => setHover(n ? n.id : null)}
      onNodeClick={(n) => onSelect(n)}
    />
  );
}
