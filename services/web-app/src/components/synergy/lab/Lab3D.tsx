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
import { reducedMotion } from "@/components/graph/motion";
import { CARD_BACK, ripplesOf } from "./effects";
import { rippleScene } from "./effects3d";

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
  /** The Magic card back, shown until the art has loaded. */
  back?: HTMLImageElement;
  node: GNode;
  /** What the canvas shows now, so it is only redrawn and uploaded to the GPU when that changes. */
  drawn?: string;
};

function draw(e: Entry, selected: boolean, glow?: string) {
  const ctx = e.canvas.getContext("2d");
  if (!ctx) return;
  const n = e.node;
  const picture = [e.img, e.back].find((i) => i && i.complete && i.naturalWidth > 0);
  const state = `${selected}|${glow ?? ""}|${picture?.src ?? ""}`;
  if (e.drawn === state) return;
  e.drawn = state;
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
  // Partners of the selected node glow.
  if (glow) {
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    ctx.shadowColor = glow;
    ctx.shadowBlur = 40;
    ctx.fillStyle = glow;
    ctx.fill();
    ctx.restore();
  }
  ctx.save();
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.closePath();
  if (picture) {
    ctx.clip();
    const s = Math.min(picture.naturalWidth, picture.naturalHeight);
    ctx.drawImage(picture, (picture.naturalWidth - s) / 2, (picture.naturalHeight - s) / 2, s, s, cx - r, cy - r, r * 2, r * 2);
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

  const still = useMemo(() => reducedMotion(), []);
  const ripples = useMemo(() => ripplesOf(graph.links, selectedId), [graph, selectedId]);
  const glows = useRef(new Map<string, string>());

  // Ripple out from the selected node, and light up its partners.
  useEffect(() => {
    glows.current = new Map(ripples.map((r) => [r.partner, r.color]));
    const fg = ref.current;
    const at = new Map((data.nodes as GNode[]).map((n) => [n.id, n]));
    const from = selectedId ? at.get(selectedId) : undefined;
    if (!fg || !from || still) return;
    return rippleScene(fg.scene(), from, ripples.flatMap((r) => {
      const node = at.get(r.partner);
      return node ? [{ ...r, node }] : [];
    }));
  }, [ripples, data, selectedId, still]);

  // The camera eases over to a newly selected node, and back out when the selection is dropped.
  const shownId = useRef(selectedId);
  useEffect(() => {
    const fg = ref.current;
    if (!fg || shownId.current === selectedId) return;
    shownId.current = selectedId;
    const ms = still ? 0 : 900;
    const node = data.nodes.find((n) => n.id === selectedId) as GNode | undefined;
    if (node?.x == null) return void fg.zoomToFit(ms, 30);
    const target = new THREE.Vector3(node.x, node.y ?? 0, node.z ?? 0);
    const eye = fg.camera().position;
    // Keep looking from the same side, closer to the node.
    const away = new THREE.Vector3(eye.x, eye.y, eye.z).sub(target).setLength(180).add(target);
    fg.cameraPosition({ x: away.x, y: away.y, z: away.z }, { x: target.x, y: target.y, z: target.z }, ms);
  }, [selectedId, data, still]);

  // Fade every node that isn't the focus or linked to it; ring the selected one.
  useEffect(() => {
    for (const [id, e] of entries.current) {
      const mat = e.sprite.material as THREE.SpriteMaterial;
      mat.opacity = focus && !neighbours.has(id) ? 0.22 : 1;
      draw(e, id === selectedId, glows.current.get(id));
    }
  }, [focus, neighbours, selectedId, ripples]);

  useEffect(() => {
    const fg = ref.current;
    if (!fg) return;
    (fg.d3Force("charge") as unknown as { strength: (v: number) => void } | undefined)?.strength(graph.nodes[0]?.kind === "keyword" ? -180 : -120);
    (fg.d3Force("link") as unknown as { distance: (v: number) => void } | undefined)?.distance(graph.nodes[0]?.kind === "keyword" ? 60 : 50);
    fg.d3ReheatSimulation();
    const t = setTimeout(() => fg.zoomToFit(still ? 0 : 700, 30), still ? 100 : 1800);
    return () => clearTimeout(t);
  }, [graph, still]);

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
        img.onload = () => draw(e, n.id === selectedId, glows.current.get(n.id));
        img.src = n.art;
        e.img = img;
        const back = new Image();
        back.crossOrigin = "anonymous";
        back.onload = () => draw(e, n.id === selectedId, glows.current.get(n.id));
        back.src = CARD_BACK;
        e.back = back;
      }
      draw(e, n.id === selectedId);
      return sprite;
    },
    // selectedId is applied by the effect above; leaving it out keeps the sprites from being rebuilt on each click.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [graph],
  );

  const touches = (l: GLink) => !!focus && (idOf(l.source) === focus || idOf(l.target) === focus);

  // With nothing faded, a big graph would have well over a thousand particles, each its own draw call.
  const particles = graph.links.length > 200 ? 1 : 3;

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
      linkColor={(l) => l.color}
      // Faded links are all but invisible, yet each would still cost a draw call every frame.
      linkVisibility={(l) => !focus || touches(l)}
      linkOpacity={0.55}
      linkWidth={(l) => (touches(l) ? 1.4 : 0.6) * (0.5 + l.opacity / 2)}
      linkDirectionalArrowLength={(l) => (showDirection && l.directed ? 4 : 0)}
      linkDirectionalArrowRelPos={0.85}
      linkDirectionalParticles={(l) => (showDirection && l.directed && !still ? (focus ? 3 : particles) : 0)}
      linkDirectionalParticleSpeed={0.006}
      linkDirectionalParticleWidth={(l) => (touches(l) ? 2.5 : 1.6)}
      linkDirectionalParticleColor={(l) => l.color}
      // A lower decay than the library's lets the graph settle with a gentle spring.
      d3VelocityDecay={0.28}
      warmupTicks={still ? 200 : 0}
      cooldownTicks={still ? 0 : 200}
      onNodeHover={(n) => {
        setHover(n ? n.id : null);
        hoverCard(n?.kind === "card" ? n.id : null, n?.sub);
      }}
      onNodeClick={(n) => onSelect(n)}
      onBackgroundClick={onBackground}
    />
  );
}
