/**
 * The 3D graph's selection effects, drawn as extra objects in the scene: a ring running out from the selected node,
 * a spark along each of its links, and a pulsing line on the strong ones. Returns a function that removes them.
 */
import * as THREE from "three";
import { pulseAt, waveAt, WAVE_MS, WAVES, type Ripple } from "./effects";

type Point = { x?: number; y?: number; z?: number };

function glow(ring: boolean): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const ctx = canvas.getContext("2d")!;
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, ring ? "rgba(255,255,255,0)" : "rgba(255,255,255,1)");
  g.addColorStop(ring ? 0.72 : 0.35, ring ? "rgba(255,255,255,0)" : "rgba(255,255,255,0.7)");
  if (ring) g.addColorStop(0.86, "rgba(255,255,255,0.9)");
  g.addColorStop(1, "rgba(255,255,255,0)");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  return new THREE.CanvasTexture(canvas);
}

export function rippleScene(scene: THREE.Scene, selected: Point, partners: (Ripple & { node: Point })[]) {
  const group = new THREE.Group();
  const dot = glow(false);
  const halo = glow(true);
  const sprite = (map: THREE.Texture, color: string) => {
    const material = new THREE.SpriteMaterial({ map, color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending });
    const s = new THREE.Sprite(material);
    group.add(s);
    return s;
  };
  const ring = sprite(halo, "#f7f5f0");
  const items = partners.map((p) => {
    const spark = sprite(dot, p.color);
    let line: THREE.Line | undefined;
    if (p.strong) {
      const geometry = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
      line = new THREE.Line(geometry, new THREE.LineBasicMaterial({ color: p.color, transparent: true, depthWrite: false, blending: THREE.AdditiveBlending }));
      line.frustumCulled = false;
      group.add(line);
    }
    return { p, spark, line };
  });
  scene.add(group);

  const at = (n: Point) => new THREE.Vector3(n.x ?? 0, n.y ?? 0, n.z ?? 0);
  const start = performance.now();
  let frame = 0;
  const step = () => {
    const elapsed = performance.now() - start;
    const from = at(selected);
    const r = elapsed < WAVE_MS * WAVES ? (elapsed % WAVE_MS) / WAVE_MS : null;
    ring.visible = r !== null;
    if (r !== null) {
      ring.position.copy(from);
      ring.scale.setScalar(20 + 90 * r);
      ring.material.opacity = 1 - r;
    }
    for (const { p, spark, line } of items) {
      const to = at(p.node);
      const t = waveAt(elapsed, p.delay);
      // Strong links keep a spark running after the wave has passed.
      const along = t ?? (p.strong && elapsed > p.delay ? (elapsed % (WAVE_MS * 2)) / (WAVE_MS * 2) : null);
      spark.visible = along !== null;
      if (along !== null) {
        spark.position.lerpVectors(from, to, along);
        spark.scale.setScalar(p.strong ? 7 + 4 * pulseAt(elapsed) : 7);
      }
      if (line) {
        const position = line.geometry.getAttribute("position") as THREE.BufferAttribute;
        position.setXYZ(0, from.x, from.y, from.z);
        position.setXYZ(1, to.x, to.y, to.z);
        position.needsUpdate = true;
        (line.material as THREE.LineBasicMaterial).opacity = 0.2 + 0.8 * pulseAt(elapsed);
      }
    }
    frame = requestAnimationFrame(step);
  };
  step();

  return () => {
    cancelAnimationFrame(frame);
    scene.remove(group);
    for (const child of group.children) {
      const object = child as THREE.Sprite | THREE.Line;
      (object.material as THREE.Material).dispose();
      if (object instanceof THREE.Line) object.geometry.dispose();
    }
    dot.dispose();
    halo.dispose();
  };
}
