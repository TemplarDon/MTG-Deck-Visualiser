/**
 * Pair synergy strength (0-100, from the analysis; 100 = a Commander Spellbook combo) as line styles and lookups.
 * Weak links stay visible but faint; strong links are thick and solid. Analyses from before strengths existed have
 * no strength, and draw as they always did.
 */
import type { SynergyEdge } from "@/api/client";

export type PairStrength = { strength: number; combo: boolean };

/** Line width and opacity for a strength. `null` keeps the old, unweighted look. */
export function strengthStroke(strength: number | null | undefined): { width: number; opacity: number } {
  if (strength == null) return { width: 2, opacity: 0.7 };
  const t = Math.max(0, Math.min(100, strength)) / 100;
  return { width: 1 + 4 * t, opacity: 0.25 + 0.75 * t };
}

/** The strength of each of a card's partners (the strongest edge of the pair). */
export function partnerStrengths(oracleId: string, edges: SynergyEdge[]): Map<string, PairStrength> {
  const out = new Map<string, PairStrength>();
  for (const e of edges) {
    const other = e.a === oracleId ? e.b : e.b === oracleId ? e.a : null;
    if (!other || other === oracleId || e.strength == null) continue;
    const have = out.get(other);
    if (!have || e.strength > have.strength) out.set(other, { strength: e.strength, combo: !!e.combo });
  }
  return out;
}

/** "Strength 72" or "Combo". */
export function strengthLabel(p: PairStrength | { strength?: number | null; combo?: boolean | null }): string {
  if (p.combo) return "Combo";
  return p.strength == null ? "" : `Strength ${p.strength}`;
}

/** Plain word for a strength: "Combo", "Strong" (75+), "Solid" (50+) or "Light". */
export function strengthWord(p: { strength?: number | null; combo?: boolean | null }): string {
  if (p.combo) return "Combo";
  if (p.strength == null) return "";
  return p.strength >= 75 ? "Strong" : p.strength >= 50 ? "Solid" : "Light";
}
