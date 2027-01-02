/**
 * Builds the React Flow nodes and edges for the Themes canvas.
 *
 * One hub node per theme (a pill with the full theme name), one card node per card in any theme, and an edge from
 * each card to each of its themes. Positions come from `forceLayout`, which is deterministic, so the picture does
 * not move when the selection changes: only the node data (highlight, fade, name labels) does.
 */
import type { Edge, Node } from "@xyflow/react";
import type { AnalysedCard } from "@/api/client";
import { forceLayout, type LayoutLink, type LayoutNode } from "@/components/graph/layout";
import { keywordOf, type SynergyModel, type Theme } from "../model";
import { partnerStrengths, strengthStroke } from "../strength";
import { isStrong, rippleDelay } from "@/components/graph/motion";
import { partnerNode, type RippleData } from "@/components/graph/Ripple";
import { isAiKeyword } from "@/components/ui/AiKeyword";
import { artImage } from "@/components/ui/cardImage";

/** Layout space in px. The canvas fits the view to the nodes, so this only sets the spacing. */
export const THEME_LAYOUT = { width: 1400, height: 900 };
export const CARD_SIZE = 64;

export type Point = { x: number; y: number };

export type HubData = {
  name: string;
  abbr: string;
  color: string;
  /** True for a keyword the AI proposed: shows the AI tag. */
  ai: boolean;
  count: number;
  active: boolean;
  index: number;
  onSelect: () => void;
};

export type CardData = {
  id: string;
  name: string;
  art?: string;
  color: string;
  /** Colour of the card's second theme, drawn as a ring on bridge cards. */
  second?: string;
  selected: boolean;
  showName: boolean;
  index: number;
  onSelect: () => void;
};

export const hubId = (keyword: string) => `hub:${keyword}`;
export const cardNodeId = (oracleId: string) => `card:${oracleId}`;

/** Theme keywords for each card in any theme, in theme order. Core cards have one, bridge cards several. */
export function themeMemberships(themes: Theme[]): Map<string, string[]> {
  const out = new Map<string, string[]>();
  for (const t of themes) {
    for (const id of [...t.core_ids, ...t.bridge_ids]) {
      const list = out.get(id) ?? [];
      if (!list.includes(t.keyword)) list.push(t.keyword);
      out.set(id, list);
    }
  }
  return out;
}

/** A hub's pill size: wide enough for the full name, taller for a stronger theme. */
export function hubSize(name: string, strength: number): { width: number; height: number } {
  const s = Math.min(100, Math.max(0, strength));
  return { width: Math.max(160, name.length * 8.5 + 70), height: 40 + Math.round((s / 100) * 12) };
}

/** Card art when the card has one, else undefined (the node then shows a coloured dot). */
export function artOf(card: AnalysedCard): string | undefined {
  return artImage(card.image_uris);
}

/** Points for every hub and every member card. Same input, same output. */
export function layoutThemes(model: SynergyModel, themes: Theme[], memberships: Map<string, string[]>): Map<string, Point> {
  const layoutNodes: LayoutNode[] = [];
  const links: LayoutLink[] = [];
  for (const t of themes) {
    const size = hubSize(keywordOf(model, t.keyword).name, t.strength);
    // Hubs are bigger than cards, so they keep their distance from each other.
    layoutNodes.push({ id: hubId(t.keyword), radius: Math.max(size.width, size.height) / 2 + 8 });
  }
  for (const [id, hubs] of memberships) {
    // A card is grouped with its first theme, so core cards cluster round their hub and bridges sit between hubs.
    layoutNodes.push({ id: cardNodeId(id), radius: CARD_SIZE / 2 + 4, group: hubId(hubs[0]) });
    hubs.forEach((h, i) => {
      links.push({ source: cardNodeId(id), target: hubId(h), strength: i === 0 ? 0.7 : 0.4, distance: 150 });
    });
  }
  return forceLayout(layoutNodes, links, {
    width: THEME_LAYOUT.width,
    height: THEME_LAYOUT.height,
    charge: -220,
    linkDistance: 150,
    groupPull: 0.15,
  });
}

export type ThemeFlowInput = {
  model: SynergyModel;
  themes: Theme[];
  memberships: Map<string, string[]>;
  points: Map<string, Point>;
  /** The selected hub's keyword (already resolved to a theme). */
  hubKeyword: string;
  /** The selected card's oracle id, or "" when none. */
  card: string;
  /** The card was picked: show its links and partners instead of the selected theme. */
  spotlight: boolean;
  onHub: (keyword: string) => void;
  onCard: (oracleId: string) => void;
};

export type ThemeFlow = {
  nodes: Node[];
  edges: Edge[];
  /** Links from the picked card to its partners. Drawn only: they don't pull on the layout. */
  links: Edge[];
};

/** Nodes and edges for the current selection. Faded nodes and edges are the ones outside the selected theme. */
export function buildThemeFlow(input: ThemeFlowInput): ThemeFlow {
  const { model, themes, memberships, points, hubKeyword, card, spotlight, onHub, onCard } = input;
  const theme = themes.find((t) => t.keyword === hubKeyword);
  const themeCards = new Set(theme ? [...theme.core_ids, ...theme.bridge_ids] : []);
  const spot = spotlight && memberships.has(card) ? card : "";

  // The picked card's partners that are on this map, strongest first.
  const strengths = spot ? partnerStrengths(spot, model.analysis.edges) : new Map();
  const partners = new Map<string, { color: string; delay: number; strength?: number; combo?: boolean }>();
  if (spot) {
    const found: { id: string; keyword: string }[] = [];
    for (const e of model.analysis.edges) {
      if (e.a === spot) found.push({ id: e.b, keyword: e.keyword_a });
      else if (e.b === spot) found.push({ id: e.a, keyword: e.keyword_b });
    }
    found.sort((a, b) => (strengths.get(b.id)?.strength ?? 0) - (strengths.get(a.id)?.strength ?? 0));
    for (const f of found) {
      if (f.id === spot || partners.has(f.id) || !memberships.has(f.id)) continue;
      partners.set(f.id, { color: keywordOf(model, f.keyword).color, delay: rippleDelay(partners.size), ...strengths.get(f.id) });
    }
  }
  const spotHubs = new Set(spot ? memberships.get(spot) : []);

  const hubNodes: Node[] = themes.map((t, index) => {
    const def = keywordOf(model, t.keyword);
    const size = hubSize(def.name, t.strength);
    const p = points.get(hubId(t.keyword)) ?? { x: 0, y: 0 };
    const data: HubData = {
      name: def.name,
      abbr: def.abbr,
      color: def.color,
      ai: isAiKeyword(def),
      count: t.card_count,
      active: t.keyword === hubKeyword,
      index,
      onSelect: () => onHub(t.keyword),
    };
    return {
      id: hubId(t.keyword),
      type: "hub",
      position: { x: p.x - size.width / 2, y: p.y - size.height / 2 },
      width: size.width,
      height: size.height,
      draggable: false,
      zIndex: 10, // hubs sit above card avatars so they stay clickable
      style: { pointerEvents: "all" }, // React Flow turns pointer events off for non-draggable, non-selectable nodes
      data: data as unknown as Record<string, unknown>,
      className: spot && !spotHubs.has(t.keyword) ? "is-faded" : undefined,
    };
  });

  const cardNodes: Node[] = [];
  const edges: Edge[] = [];
  let index = 0;
  for (const [id, hubs] of memberships) {
    const c = model.cardById.get(id);
    const p = points.get(cardNodeId(id));
    if (!c || !p) continue;
    const inTheme = themeCards.has(id);
    const selected = id === card;
    const partner = partners.get(id);
    const faded = spot ? !selected && !partner : Boolean(theme) && !inTheme && !selected;
    const data: CardData = {
      id,
      name: c.name,
      art: artOf(c),
      color: keywordOf(model, hubs[0]).color,
      second: hubs[1] ? keywordOf(model, hubs[1]).color : undefined,
      selected,
      showName: selected, // other names show on hover or keyboard focus, so a big theme doesn't bury the graph in labels
      index: Math.min(index, 40),
      onSelect: () => onCard(id),
    };
    index += 1;
    const node: Node = {
      id: cardNodeId(id),
      type: "card",
      position: { x: p.x - CARD_SIZE / 2, y: p.y - CARD_SIZE / 2 },
      width: CARD_SIZE,
      height: CARD_SIZE,
      draggable: false,
      style: { pointerEvents: "all" },
      className: faded ? "is-faded" : undefined,
      data: data as unknown as Record<string, unknown>,
    };
    cardNodes.push(partner ? partnerNode(node, partner.color, partner.delay) : node);
    for (const [n, h] of hubs.entries()) {
      const onEdge = spot ? selected : h === hubKeyword || selected;
      // Constellation lines: a card's line to its own theme is solid, a bridge card's lines to its other themes dashed.
      const bridge = n > 0;
      const color = keywordOf(model, h).color;
      edges.push({
        id: `${cardNodeId(id)}>${hubId(h)}`,
        source: hubId(h),
        target: cardNodeId(id),
        // The picked card's own theme lines ripple too, from the card towards the hub.
        ...(spot && selected
          ? { type: "ripple", data: { wave: spot, from: "target", delay: 0, strong: false, color } satisfies RippleData }
          : { type: "default", animated: !spot && h === hubKeyword }),
        className: onEdge ? undefined : "is-faded",
        selectable: false,
        style: { stroke: color, strokeWidth: selected ? 2 : 1.1, opacity: 0.55, strokeDasharray: bridge ? "4 5" : undefined },
      });
    }
  }

  const links: Edge[] = [...partners].map(([id, p]) => ({
    id: `link:${spot}>${id}`,
    source: cardNodeId(spot),
    target: cardNodeId(id),
    type: "ripple",
    selectable: false,
    style: { stroke: p.color, strokeWidth: strengthStroke(p.strength).width, opacity: strengthStroke(p.strength).opacity },
    data: { wave: spot, from: "source", delay: p.delay, strong: isStrong(p), color: p.color } satisfies RippleData,
  }));

  return { nodes: [...hubNodes, ...cardNodes], edges, links };
}
