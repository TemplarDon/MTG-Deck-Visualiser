/** Shared settings for the graph effects: reduced motion, and which links count as strong enough to pulse. */

export function reducedMotion(): boolean {
  return typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
}

/** A link pulses when it is a combo or its pair strength is this high ("Strong" in the pair-strength list). */
export const STRONG_STRENGTH = 75;

export function isStrong(p: { strength?: number | null; combo?: boolean | null } | undefined): boolean {
  return !!p && (!!p.combo || (p.strength ?? 0) >= STRONG_STRENGTH);
}

/** The ripple starts with the first link and reaches the later ones a moment after. */
export function rippleDelay(index: number): number {
  return Math.min(index * 30, 540);
}
