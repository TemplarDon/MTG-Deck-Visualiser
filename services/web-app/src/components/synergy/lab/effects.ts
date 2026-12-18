/** Selection effects shared by the 2D and 3D force graphs: which links ripple, and when. */
import { rippleDelay } from "@/components/graph/motion";
import type { LabLink } from "./labGraph";

export const CARD_BACK = "https://backs.scryfall.io/small/0/a/0aeebaf5-8c7d-4636-9e82-8c27447861f7.jpg";
/** How long the wave takes to run from the selected node to a partner, and how often it runs. */
export const WAVE_MS = 800;
export const WAVES = 2;
export const PULSE_MS = 1800;

export type Ripple = { partner: string; delay: number; strong: boolean; color: string };

/** One entry per partner of the selected node, strongest first. `links` must still name their ends by id. */
export function ripplesOf(links: LabLink[], selected: string | undefined): Ripple[] {
  if (!selected) return [];
  return links
    .filter((l) => (l.source === selected) !== (l.target === selected))
    .sort((a, b) => Number(b.strong) - Number(a.strong) || b.width - a.width)
    .map((l, i) => ({
      partner: l.source === selected ? l.target : l.source,
      delay: rippleDelay(i),
      strong: l.strong,
      color: l.color,
    }));
}

/** 0 to 1 while the wave is on its way along a link, otherwise null. */
export function waveAt(elapsed: number, delay: number): number | null {
  const t = (elapsed - delay) / WAVE_MS;
  return t >= 0 && t < WAVES ? t % 1 : null;
}

/** 0 to 1 and back, for the pulse of strong links. */
export function pulseAt(elapsed: number): number {
  return 0.5 - 0.5 * Math.cos((2 * Math.PI * elapsed) / PULSE_MS);
}
