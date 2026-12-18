"use client";
/** 2D force graph (react-force-graph-2d, canvas). Loaded only in the browser through LabView's dynamic import. */
import { useEffect, useMemo, useRef, useState } from "react";
import { forceCollide } from "d3-force";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import type { LabGraph, LabLink, LabNode } from "./labGraph";
import { cardPicture, hoverCard } from "@/components/ui/cardRegistry";

type Props = {
  graph: LabGraph;
  width: number;
  height: number;
  showDirection: boolean;
  selectedId?: string;
  onSelect: (node: LabNode) => void;
  onBackground: () => void;
};

type GNode = LabNode & { x?: number; y?: number };
type GLink = Omit<LabLink, "source" | "target"> & { source: string | GNode; target: string | GNode };

const idOf = (end: string | GNode) => (typeof end === "string" ? end : end.id);

export default function Lab2D({ graph, width, height, showDirection, selectedId, onSelect, onBackground }: Props) {
  const ref = useRef<ForceGraphMethods<GNode, GLink> | undefined>(undefined);
  const [hover, setHover] = useState<string | null>(null);
  const images = useRef(new Map<string, HTMLImageElement>());

  // Copy: the library mutates nodes and links (positions, object references).
  const data = useMemo(
    () => ({ nodes: graph.nodes.map((n) => ({ ...n })), links: graph.links.map((l) => ({ ...l })) as GLink[] }),
    [graph],
  );

  // Hover, or else the selected node, dims everything not linked to it.
  const focus = hover ?? selectedId ?? null;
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

  // Spread the nodes out: more repulsion, and no two bubbles may overlap.
  useEffect(() => {
    const fg = ref.current;
    if (!fg) return;
    const cards = graph.nodes[0]?.kind === "card";
    (fg.d3Force("charge") as unknown as { strength: (v: number) => void } | undefined)?.strength(cards ? -160 : -140);
    (fg.d3Force("link") as unknown as { distance: (v: number) => void } | undefined)?.distance(cards ? 70 : 90);
    fg.d3Force("collide", forceCollide<GNode>((n) => Math.sqrt(n.val) * 4 + (cards ? 6 : 14)) as never);
    fg.d3ReheatSimulation();
    const t = setTimeout(() => fg.zoomToFit(400, 40), 1800);
    return () => clearTimeout(t);
  }, [graph]);

  function image(url: string): HTMLImageElement | undefined {
    let img = images.current.get(url);
    if (!img) {
      img = new Image();
      img.src = url;
      images.current.set(url, img);
    }
    return img.complete && img.naturalWidth > 0 ? img : undefined;
  }

  return (
    <ForceGraph2D<GNode, GLink>
      ref={ref}
      graphData={data}
      width={width}
      height={height}
      backgroundColor="#1a1d24"
      nodeId="id"
      nodeVal={(n) => n.val}
      nodeLabel={(n) => n.kind === "card" && cardPicture(n.id) ? "" : `${n.name}<br/><span style="opacity:.75">${n.sub}</span>`}
      linkLabel={(l) => l.label}
      linkColor={(l) => {
        const dim = focus && !(idOf(l.source) === focus || idOf(l.target) === focus);
        if (dim) return "rgba(142,148,162,0.08)";
        // Weak pairs are faint, strong ones solid (hex colour + alpha byte).
        return /^#[0-9a-f]{6}$/i.test(l.color) && l.opacity < 1
          ? l.color + Math.round(l.opacity * 255).toString(16).padStart(2, "0")
          : l.color;
      }}
      linkWidth={(l) => (focus && (idOf(l.source) === focus || idOf(l.target) === focus) ? l.width + 1 : l.width)}
      linkDirectionalArrowLength={(l) => (showDirection && l.directed ? 5 : 0)}
      linkDirectionalArrowRelPos={0.92}
      linkDirectionalParticles={(l) => (showDirection && l.directed ? 2 : 0)}
      linkDirectionalParticleSpeed={0.006}
      linkDirectionalParticleWidth={(l) => (focus && (idOf(l.source) === focus || idOf(l.target) === focus) ? 3 : 2)}
      linkDirectionalParticleColor={(l) => l.color}
      cooldownTicks={160}
      onNodeHover={(n) => {
        setHover(n ? n.id : null);
        hoverCard(n?.kind === "card" ? n.id : null, n?.sub);
      }}
      onNodeClick={(n) => onSelect(n)}
      onBackgroundClick={onBackground}
      nodeCanvasObjectMode={() => "replace"}
      nodeCanvasObject={(n, ctx, scale) => {
        const r = Math.sqrt(n.val) * 4;
        const x = n.x ?? 0;
        const y = n.y ?? 0;
        const dim = focus && !neighbours.has(n.id);
        ctx.globalAlpha = dim ? 0.18 : 1;
        // Bubble: card art clipped to a circle, or a filled dot.
        const img = n.art ? image(n.art) : undefined;
        ctx.save();
        ctx.beginPath();
        ctx.arc(x, y, r, 0, 2 * Math.PI);
        ctx.closePath();
        if (img) {
          ctx.clip();
          const s = Math.min(img.naturalWidth, img.naturalHeight);
          ctx.drawImage(img, (img.naturalWidth - s) / 2, (img.naturalHeight - s) / 2, s, s, x - r, y - r, r * 2, r * 2);
        } else {
          ctx.fillStyle = n.color;
          ctx.fill();
        }
        ctx.restore();
        ctx.beginPath();
        ctx.arc(x, y, r, 0, 2 * Math.PI);
        ctx.lineWidth = n.id === selectedId ? 3 / scale + 1 : 1.5;
        ctx.strokeStyle = n.id === selectedId ? "#f7f5f0" : n.color;
        ctx.stroke();
        // Name above the bubble: always for keywords, for cards when zoomed in or related to the focus.
        if (n.kind === "keyword" || scale > 1.6 || (focus && neighbours.has(n.id))) {
          const size = Math.max(10 / scale, n.kind === "keyword" ? 4 : 2.5);
          ctx.font = `600 ${size}px "IBM Plex Sans", sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "bottom";
          ctx.fillStyle = "#ece9e2";
          ctx.fillText(n.name, x, y - r - 2 / scale);
        }
        ctx.globalAlpha = 1;
      }}
      nodePointerAreaPaint={(n, color, ctx) => {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(n.x ?? 0, n.y ?? 0, Math.sqrt(n.val) * 4 + 2, 0, 2 * Math.PI);
        ctx.fill();
      }}
    />
  );
}
