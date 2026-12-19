import type { FocusGraph } from "@/api/client";
import type { PairLink } from "./LinkBreakdown";

/** The links of one pair seen from `self`, strongest first: "a" figures are always self's. */
export function pairLinks(edges: FocusGraph["edges"], self: string, partner: string): PairLink[] {
  const out: PairLink[] = [];
  for (const e of edges) {
    if (e.a === self && e.b === partner) {
      out.push({ keyword: e.keyword_a, partner_keyword: e.keyword_b, breakdown: e.breakdown });
    } else if (e.b === self && e.a === partner) {
      const b = e.breakdown;
      out.push({
        keyword: e.keyword_b,
        partner_keyword: e.keyword_a,
        breakdown: b && { ...b, engine_a: b.engine_b, engine_b: b.engine_a, cost_a: b.cost_b, cost_b: b.cost_a },
      });
    }
  }
  return out.sort((x, y) => (y.breakdown?.value ?? 0) - (x.breakdown?.value ?? 0));
}
