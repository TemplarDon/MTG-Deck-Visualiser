"use client";
/** 2D force graph (react-force-graph-2d, canvas). Loaded only in the browser through LabView's dynamic import. */
import { useEffect, useMemo, useRef, useState } from "react";
import { forceCollide } from "d3-force";
import ForceGraph2D, { type ForceGraphMethods } from "react-force-graph-2d";
import type { LabGraph, LabLink, LabNode } from "./labGraph";
import { cardPicture, hoverCard } from "@/components/ui/cardRegistry";
import { reducedMotion } from "@/components/graph/motion";
import { CARD_BACK, pulseAt, ripplesOf, WAVE_MS, waveAt, WAVES } from "./effects";
import { newPicture } from "@/components/ui/cardImage";
import { canvasColours } from "@/components/graph/tokens";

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

/** Side of a cached round picture, px. Big enough for a node at the closest zoom. */
const DISC = 192;

/** The middle of a picture cut to a circle. Done once: clipping every node on every frame is slow. */
function disc(img: HTMLImageElement): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = DISC;
  const ctx = canvas.getContext("2d")!;
  ctx.beginPath();
  ctx.arc(DISC / 2, DISC / 2, DISC / 2, 0, 2 * Math.PI);
  ctx.clip();
  ctx.imageSmoothingQuality = "high";
  const s = Math.min(img.naturalWidth, img.naturalHeight);
  ctx.drawImage(img, (img.naturalWidth - s) / 2, (img.naturalHeight - s) / 2, s, s, 0, 0, DISC, DISC);
  return canvas;
}

export default function Lab2D({ graph, width, height, showDirection, selectedId, onSelect, onBackground }: Props) {
  const ref = useRef<ForceGraphMethods<GNode, GLink> | undefined>(undefined);
  const [hover, setHover] = useState<string | null>(null);
  const images = useRef(new Map<string, HTMLImageElement>());
  const discs = useRef(new Map<string, HTMLCanvasElement>());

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

  const still = useMemo(() => reducedMotion(), []);
  const ripples = useMemo(() => ripplesOf(graph.links, selectedId), [graph, selectedId]);
  const rippleStart = useRef(0);
  useEffect(() => {
    rippleStart.current = performance.now();
  }, [ripples]);

  // The camera eases over to a newly selected node, and back out when the selection is dropped.
  const shownId = useRef(selectedId);
  useEffect(() => {
    const fg = ref.current;
    if (!fg || shownId.current === selectedId) return;
    shownId.current = selectedId;
    const ms = still ? 0 : 750;
    const node = data.nodes.find((n) => n.id === selectedId) as GNode | undefined;
    if (node?.x != null && node.y != null) {
      fg.centerAt(node.x, node.y, ms);
      fg.zoom(Math.min(4, Math.max(2, fg.zoom())), ms);
    } else fg.zoomToFit(ms, 40);
  }, [selectedId, data, still]);

  /** Under the nodes: the wave running out along the selected node's links, and the pulse of the strong ones. */
  function drawRipples(ctx: CanvasRenderingContext2D, scale: number) {
    if (still || !ripples.length) return;
    const at = new Map((data.nodes as GNode[]).map((n) => [n.id, n]));
    const from = at.get(selectedId!);
    if (from?.x == null || from.y == null) return;
    const elapsed = performance.now() - rippleStart.current;
    ctx.save();
    ctx.lineCap = "round";
    for (const r of ripples) {
      const to = at.get(r.partner);
      if (to?.x == null || to.y == null) continue;
      const dx = to.x - from.x;
      const dy = to.y - from.y;
      if (r.strong) {
        ctx.globalAlpha = 0.12 + 0.4 * pulseAt(elapsed);
        ctx.strokeStyle = r.color;
        ctx.lineWidth = 8 / scale;
        ctx.beginPath();
        ctx.moveTo(from.x, from.y);
        ctx.lineTo(to.x, to.y);
        ctx.stroke();
      }
      const t = waveAt(elapsed, r.delay);
      if (t !== null) {
        const tail = Math.max(0, t - 0.22);
        ctx.globalAlpha = 1;
        ctx.strokeStyle = canvasColours().strong;
        ctx.lineWidth = 3.5 / scale;
        ctx.beginPath();
        ctx.moveTo(from.x + dx * tail, from.y + dy * tail);
        ctx.lineTo(from.x + dx * t, from.y + dy * t);
        ctx.stroke();
      }
    }
    if (elapsed < WAVE_MS * WAVES) {
      const t = (elapsed % WAVE_MS) / WAVE_MS;
      ctx.globalAlpha = 1 - t;
      ctx.strokeStyle = canvasColours().strong;
      ctx.lineWidth = 2 / scale;
      ctx.beginPath();
      ctx.arc(from.x, from.y, Math.sqrt(from.val) * 4 + 30 * t, 0, 2 * Math.PI);
      ctx.stroke();
    }
    ctx.restore();
  }

  // Spread the nodes out: more repulsion, and no two bubbles may overlap.
  useEffect(() => {
    const fg = ref.current;
    if (!fg) return;
    const cards = graph.nodes[0]?.kind === "card";
    (fg.d3Force("charge") as unknown as { strength: (v: number) => void } | undefined)?.strength(cards ? -160 : -140);
    (fg.d3Force("link") as unknown as { distance: (v: number) => void } | undefined)?.distance(cards ? 70 : 90);
    fg.d3Force("collide", forceCollide<GNode>((n) => Math.sqrt(n.val) * 4 + (cards ? 6 : 14)) as never);
    fg.d3ReheatSimulation();
    const t = setTimeout(() => fg.zoomToFit(still ? 0 : 600, 40), still ? 100 : 1800);
    return () => clearTimeout(t);
  }, [graph, still]);

  function image(url: string): HTMLCanvasElement | undefined {
    const done = discs.current.get(url);
    if (done) return done;
    let img = images.current.get(url);
    if (!img) {
      img = newPicture(url);
      images.current.set(url, img);
    }
    if (!img.complete || img.naturalWidth === 0) return undefined;
    const round = disc(img);
    discs.current.set(url, round);
    return round;
  }

  return (
    <ForceGraph2D<GNode, GLink>
      ref={ref}
      graphData={data}
      width={width}
      height={height}
      backgroundColor={canvasColours().surface}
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
      linkDirectionalParticles={(l) => (showDirection && l.directed && !still ? 2 : 0)}
      linkDirectionalParticleSpeed={0.006}
      linkDirectionalParticleWidth={(l) => (focus && (idOf(l.source) === focus || idOf(l.target) === focus) ? 3 : 2)}
      linkDirectionalParticleColor={(l) => l.color}
      // A lower decay than the library's lets the graph settle with a gentle spring.
      d3VelocityDecay={0.28}
      warmupTicks={still ? 200 : 0}
      cooldownTicks={still ? 0 : 160}
      // Keep drawing while a selection pulses.
      autoPauseRedraw={still || !selectedId}
      onRenderFramePre={drawRipples}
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
        const img = n.art ? (image(n.art) ?? image(CARD_BACK)) : undefined;
        // Partners of the selected node glow, brightest as the wave reaches them.
        const partner = ripples.find((p) => p.partner === n.id);
        if (partner) {
          const t = still ? 1 : (performance.now() - rippleStart.current - partner.delay) / WAVE_MS;
          ctx.save();
          ctx.beginPath();
          ctx.arc(x, y, r, 0, 2 * Math.PI);
          ctx.shadowColor = partner.color;
          ctx.shadowBlur = t < 0.6 ? 0 : t < 1.6 ? 36 : 16;
          ctx.fillStyle = partner.color;
          ctx.fill();
          ctx.restore();
        }
        if (img) {
          ctx.drawImage(img, x - r, y - r, r * 2, r * 2);
        } else {
          ctx.beginPath();
          ctx.arc(x, y, r, 0, 2 * Math.PI);
          ctx.fillStyle = n.color;
          ctx.fill();
        }
        ctx.beginPath();
        ctx.arc(x, y, r, 0, 2 * Math.PI);
        ctx.lineWidth = n.id === selectedId ? 3 / scale + 1 : 1.5;
        ctx.strokeStyle = n.id === selectedId ? canvasColours().strong : n.color;
        ctx.stroke();
        // Name above the bubble: always for keywords, for cards when zoomed in or related to the focus.
        if (n.kind === "keyword" || scale > 1.6 || (focus && neighbours.has(n.id))) {
          const size = Math.max(10 / scale, n.kind === "keyword" ? 4 : 2.5);
          ctx.font = `600 ${size}px "IBM Plex Sans", sans-serif`;
          ctx.textAlign = "center";
          ctx.textBaseline = "bottom";
          ctx.fillStyle = canvasColours().text;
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
