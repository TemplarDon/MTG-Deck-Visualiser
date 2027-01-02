/**
 * Graph data for the experimental "Graph lab" view (react-force-graph).
 *
 * Direction: a synergy link points from the ENABLER to the PAYOFF when the tags say so. A card holds each of its
 * keywords as an enabler, a payoff, or both. For a link between card A (keyword a) and card B (keyword b):
 *   - A holds a as enabler and B holds b as payoff -> A → B
 *   - A holds a as payoff and B holds b as enabler -> B → A
 *   - otherwise (both enablers, both payoffs, or both roles on one side) the link has no direction.
 * Two cards can share several links; the pair gets a direction only when all its directed links agree.
 * Keyword mode uses each keyword's role counts in this deck the same way.
 */
import type { AnalysedCard, KeywordDef } from "@/api/client";
import { keywordOf, type SynergyModel } from "../model";
import { strengthLabel, strengthStroke } from "../strength";
import { isStrong } from "@/components/graph/motion";
import { artImage } from "@/components/ui/cardImage";
import { NEUTRAL_COLOUR } from "@/components/graph/tokens";

export type LabNode = {
  id: string;
  name: string;
  color: string;
  val: number; // node size
  art?: string;
  kind: "card" | "keyword";
  sub: string; // tooltip second line
};

export type LabLink = {
  source: string;
  target: string;
  directed: boolean; // true: source is the enabler, target the payoff
  color: string;
  width: number;
  /** 0-1 line opacity from the pair's strength (1 when the analysis has none). */
  opacity: number;
  /** A combo or a heavy pair: it pulses when one of its ends is selected. */
  strong: boolean;
  label: string;
};

export type LabGraph = { nodes: LabNode[]; links: LabLink[] };

const NEUTRAL = NEUTRAL_COLOUR;

function rolesOf(card: AnalysedCard, keyword: string): Set<string> {
  return new Set(card.tags.filter((t) => t.keyword === keyword).map((t) => t.role));
}

function artOf(card: AnalysedCard): string | undefined {
  return artImage(card.image_uris);
}

/** The colour of a card: its first engine keyword, else its first keyword, else neutral. */
function cardColour(model: SynergyModel, card: AnalysedCard): string {
  const defs = card.tags.map((t) => keywordOf(model, t.keyword));
  return (defs.find((d) => d.engine) ?? defs[0])?.color ?? NEUTRAL;
}

export function cardGraph(model: SynergyModel, onlyKeyword?: string): LabGraph {
  const cards = model.synergy.filter((c) => c.links > 0);
  const byId = new Map(cards.map((c) => [c.oracle_id, c]));

  type Pair = {
    a: string; b: string; forward: number; backward: number; plain: number; labels: Set<string>; kw: string;
    strength?: number; combo: boolean;
  };
  const pairs = new Map<string, Pair>();
  for (const e of model.analysis.edges) {
    const A = byId.get(e.a);
    const B = byId.get(e.b);
    if (!A || !B) continue;
    if (onlyKeyword && e.keyword_a !== onlyKeyword && e.keyword_b !== onlyKeyword) continue;
    const [a, b, ka, kb, CA, CB] = e.a < e.b ? [e.a, e.b, e.keyword_a, e.keyword_b, A, B] : [e.b, e.a, e.keyword_b, e.keyword_a, B, A];
    const key = `${a}|${b}`;
    const p = pairs.get(key) ?? { a, b, forward: 0, backward: 0, plain: 0, labels: new Set<string>(), kw: ka, combo: false };
    if (e.strength != null) p.strength = Math.max(p.strength ?? 0, e.strength);
    if (e.combo) p.combo = true;
    const ra = rolesOf(CA, ka);
    const rb = rolesOf(CB, kb);
    const aEnables = ra.has("enabler") && !ra.has("payoff") && rb.has("payoff") && !rb.has("enabler");
    const bEnables = ra.has("payoff") && !ra.has("enabler") && rb.has("enabler") && !rb.has("payoff");
    const na = keywordOf(model, ka).name;
    const nb = keywordOf(model, kb).name;
    if (aEnables) {
      p.forward += 1;
      p.labels.add(`${na} → ${nb}`);
      p.kw = ka;
    } else if (bEnables) {
      p.backward += 1;
      p.labels.add(`${nb} → ${na}`);
      p.kw = kb;
    } else {
      p.plain += 1;
      p.labels.add(`${na} + ${nb}`);
    }
    pairs.set(key, p);
  }

  const used = new Set<string>();
  const links: LabLink[] = [];
  for (const p of pairs.values()) {
    used.add(p.a);
    used.add(p.b);
    const forwardOnly = p.forward > 0 && p.backward === 0;
    const backwardOnly = p.backward > 0 && p.forward === 0;
    const directed = forwardOnly || backwardOnly;
    const total = p.forward + p.backward + p.plain;
    links.push({
      source: backwardOnly ? p.b : p.a,
      target: backwardOnly ? p.a : p.b,
      directed,
      color: directed ? keywordOf(model, p.kw).color : NEUTRAL,
      // With strengths: width and opacity follow the pair's strength. Without: the old count-based width.
      width: p.strength != null ? 0.4 + (strengthStroke(p.strength).width - 1) * 0.9 : Math.min(4, 0.6 + total * 0.5),
      opacity: p.strength != null ? strengthStroke(p.strength).opacity : 1,
      strong: isStrong(p),
      label: [...p.labels].join(" · ") + (p.strength != null ? ` · ${strengthLabel(p)}` : ""),
    });
  }

  const nodes: LabNode[] = cards
    .filter((c) => used.has(c.oracle_id))
    .map((c) => ({
      id: c.oracle_id,
      name: c.name,
      color: cardColour(model, c),
      val: 1 + c.score / 12,
      art: artOf(c),
      kind: "card" as const,
      sub: `Synergy ${c.score} · ${c.links} links`,
    }));
  return { nodes, links };
}

export function keywordGraph(model: SynergyModel): LabGraph {
  const nodes: LabNode[] = model.mapKeywords.map((s) => {
    const def: KeywordDef = keywordOf(model, s.keyword);
    // Picture for the keyword: the art of its best-scoring card in this deck.
    const best = s.oracle_ids
      .map((id) => model.cardById.get(id))
      .filter((c): c is AnalysedCard => !!c)
      .sort((a, b) => b.score - a.score)[0];
    return {
      art: best ? artOf(best) : undefined,
      id: s.keyword,
      name: def.name,
      color: def.color,
      val: 2 + s.count,
      kind: "keyword" as const,
      sub: `${s.count} cards · ${s.enabler_count} enablers · ${s.payoff_count} payoffs`,
    };
  });
  const stat = model.statById;
  const lean = (id: string) => {
    const s = stat.get(id);
    if (!s) return "none";
    if (s.enabler_count > 0 && s.payoff_count === 0) return "enabler";
    if (s.payoff_count > 0 && s.enabler_count === 0) return "payoff";
    return "both";
  };
  const links: LabLink[] = model.pairs.map((p) => {
    const la = lean(p.a);
    const lb = lean(p.b);
    const aToB = la === "enabler" && lb === "payoff";
    const bToA = la === "payoff" && lb === "enabler";
    const directed = aToB || bToA;
    const src = bToA ? p.b : p.a;
    const dst = bToA ? p.a : p.b;
    return {
      source: src,
      target: dst,
      directed,
      color: directed ? keywordOf(model, src).color : NEUTRAL,
      width: Math.min(8, 1 + Math.log2(1 + p.weight)),
      opacity: 1,
      strong: p.weight >= model.maxWeight * 0.6,
      label: `${keywordOf(model, src).name} ${directed ? "→" : "+"} ${keywordOf(model, dst).name} · ${p.weight} card pairs`,
    };
  });
  // Keywords with no link in this deck would only float far away and shrink the picture; leave them out.
  // A keyword paired with itself (two planeswalkers) is a loop that draws nothing useful in a force graph.
  const real = links.filter((l) => l.source !== l.target);
  const linked = new Set(real.flatMap((l) => [l.source, l.target]));
  return { nodes: nodes.filter((n) => linked.has(n.id)), links: real };
}
