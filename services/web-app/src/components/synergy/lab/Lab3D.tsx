"use client";
/**
 * 3D force graph (react-force-graph-3d, WebGL via three.js). Loaded only in the browser through LabView's dynamic import.
 * Each node is a camera-facing sprite: its name on top and a round picture below (card art, or for a keyword the art of
 * its best card). Scryfall serves images with CORS, so they can be used as WebGL textures.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import ForceGraph3D, { type ForceGraphMethods } from "react-force-graph-3d";
import * as THREE from "three";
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

type GNode = LabNode & { x?: number; y?: number; z?: number };
type GLink = Omit<LabLink, "source" | "target"> & { source: string | GNode; target: string | GNode };

const idOf = (end: string | GNode) => (typeof end === "string" ? end : end.id);

// Sprite canvas: label band on top, round picture below.
const W = 512;
const LABEL_H = 96;
const PIC = 300;
const H = LABEL_H + PIC + 24;

type Entry = {
  sprite: THREE.Sprite;
  canvas: HTMLCanvasElement;
  texture: THREE.CanvasTexture;
  img?: HTMLImageElement;
  node: GNode;
};

function draw(e: Entry, selected: boolean) {
  const ctx = e.canvas.getContext("2d");
  if (!ctx) return;
  const n = e.node;
  ctx.clearRect(0, 0, W, H);
  // Name above the picture, on a dark pill so it reads against links.
  ctx.font = `700 ${n.kind === "keyword" ? 46 : 40}px "IBM Plex Sans", "Segoe UI", sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  const label = n.name.length > 24 ? `${n.name.slice(0, 23)}…` : n.name;
  const tw = Math.min(W - 8, ctx.measureText(label).width + 36);
  ctx.fillStyle = "rgba(17,19,24,0.85)";
  ctx.beginPath();
  ctx.roundRect((W - tw) / 2, 12, tw, LABEL_H - 24, 30);
  ctx.fill();
  ctx.fillStyle = "#ece9e2";
  ctx.fillText(label, W / 2, LABEL_H / 2);
  // Picture: art clipped to a circle, or a filled circle in the node's colour.
  const cx = W / 2;
  const cy = LABEL_H + 12 + PIC / 2;
  const r = PIC / 2 - 10;
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.closePath();
  if (e.img && e.img.complete && e.img.naturalWidth > 0) {
    ctx.clip();
    const s = Math.min(e.img.naturalWidth, e.img.naturalHeight);
    ctx.drawImage(e.img, (e.img.naturalWidth - s) / 2, (e.img.naturalHeight - s) / 2, s, s, cx - r, cy - r, r * 2, r * 2);
  } else {
    ctx.fillStyle = n.color;
    ctx.fill();
  }
  ctx.restore();
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.lineWidth = selected ? 20 : 12;
  ctx.strokeStyle = selected ? "#f7f5f0" : n.color;
  ctx.stroke();
  e.texture.needsUpdate = true;
}

export default function Lab3D({ graph, width, height, showDirection, selectedId, onSelect, onBackground }: Props) {
  const ref = useRef<ForceGraphMethods<GNode, GLink> | undefined>(undefined);
  const [hover, setHover] = useState<string | null>(null);
  const entries = useRef(new Map<string, Entry>());
  const data = useMemo(
    () => ({ nodes: graph.nodes.map((n) => ({ ...n })), links: graph.links.map((l) => ({ ...l })) as GLink[] }),
    [graph],
  );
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

  // Fade every node that isn't the focus or linked to it; ring the selected one.
  useEffect(() => {
    for (const [id, e] of entries.current) {
      const mat = e.sprite.material as THREE.SpriteMaterial;
      mat.opacity = focus && !neighbours.has(id) ? 0.22 : 1;
      draw(e, id === selectedId);
    }
  }, [focus, neighbours, selectedId]);

  useEffect(() => {
    const fg = ref.current;
    if (!fg) return;
    (fg.d3Force("charge") as unknown as { strength: (v: number) => void } | undefined)?.strength(graph.nodes[0]?.kind === "keyword" ? -180 : -120);
    (fg.d3Force("link") as unknown as { distance: (v: number) => void } | undefined)?.distance(graph.nodes[0]?.kind === "keyword" ? 60 : 50);
    fg.d3ReheatSimulation();
    const t = setTimeout(() => fg.zoomToFit(700, 30), 1800);
    return () => clearTimeout(t);
  }, [graph]);

  // Built once per graph: react-force-graph calls it for every node when the graph changes.
  const nodeObject = useCallback(
    (n: GNode) => {
      const canvas = document.createElement("canvas");
      canvas.width = W;
      canvas.height = H;
      const texture = new THREE.CanvasTexture(canvas);
      texture.colorSpace = THREE.SRGBColorSpace;
      const material = new THREE.SpriteMaterial({ map: texture, transparent: true, depthWrite: false });
      const sprite = new THREE.Sprite(material);
      const size = n.kind === "keyword" ? 44 + Math.sqrt(n.val) * 8 : 22 + Math.sqrt(n.val) * 6;
      sprite.scale.set(size, (size * H) / W, 1);
      // Shift up so the picture's centre (not the label) sits on the node position, where links meet.
      sprite.center.set(0.5, (H - (LABEL_H + 12 + PIC / 2)) / H);
      const e: Entry = { sprite, canvas, texture, node: n };
      entries.current.set(n.id, e);
      if (n.art) {
        const img = new Image();
        img.crossOrigin = "anonymous";
        img.onload = () => draw(e, n.id === selectedId);
        img.src = n.art;
        e.img = img;
      }
      draw(e, n.id === selectedId);
      return sprite;
    },
    // selectedId is applied by the effect above; leaving it out keeps the sprites from being rebuilt on each click.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [graph],
  );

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
      nodeThreeObject={nodeObject}
      nodeLabel={(n) => n.kind === "card" && cardPicture(n.id) ? "" : `<b>${n.name}</b><br/><span style="opacity:.75">${n.sub}</span>`}
      linkLabel={(l) => l.label}
      linkColor={(l) => (focus && !touches(l) ? "rgba(142,148,162,0.05)" : l.color)}
      linkOpacity={0.55}
      linkWidth={(l) => (touches(l) ? 1.4 : 0.6) * (0.5 + l.opacity / 2)}
      linkDirectionalArrowLength={(l) => (showDirection && l.directed ? 4 : 0)}
      linkDirectionalArrowRelPos={0.85}
      linkDirectionalParticles={(l) => (showDirection && l.directed && (!focus || touches(l)) ? 3 : 0)}
      linkDirectionalParticleSpeed={0.006}
      linkDirectionalParticleWidth={(l) => (touches(l) ? 2.5 : 1.6)}
      linkDirectionalParticleColor={(l) => l.color}
      cooldownTicks={200}
      onNodeHover={(n) => {
        setHover(n ? n.id : null);
        hoverCard(n?.kind === "card" ? n.id : null, n?.sub);
      }}
      onNodeClick={(n) => onSelect(n)}
      onBackgroundClick={onBackground}
    />
  );
}
