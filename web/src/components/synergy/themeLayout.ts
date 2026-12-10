/**
 * Themes view layout. Theme hubs sit on a circle. Each card is pulled toward its hubs with d3-force
 * link forces, so a bridge card (two or more themes) settles between its hubs. The simulation runs a
 * fixed number of ticks up front, so there is no animation and the result is the same every time.
 */
import { forceCollide, forceLink, forceManyBody, forceSimulation } from "d3-force";
import type { SimulationNodeDatum } from "d3-force";
import { THEMES_CENTRE, THEMES_RADIUS, THEMES_SIZE, ringPositions } from "./layout";
import type { Point } from "./layout";

export type ThemeMember = { id: string; hubs: string[] };

type HubNode = SimulationNodeDatum & { hub: string; radius: number };
type CardNode = SimulationNodeDatum & { id: string };

const TICKS = 300;
/** Distance a card wants from each of its hubs. */
const LINK_DISTANCE = 70;
/** Keep a card's centre this far from a hub's centre, so it doesn't sit under the hub's pill. */
const HUB_CLEARANCE = 60;
const CARD_CLEARANCE = 11;
const EDGE_PADDING = 14;

/**
 * Positions for hubs and member cards. `members` are the cards in at least one theme, with their hubs
 * in theme order. Returns a point for each hub and each member card.
 */
export function layoutThemes(hubIds: string[], members: ThemeMember[]): { hubs: Map<string, Point>; cards: Map<string, Point> } {
  const hubPoints = ringPositions(hubIds, THEMES_CENTRE, THEMES_RADIUS);
  const hubNodes: HubNode[] = hubIds.map((hub) => {
    const p = hubPoints.get(hub)!;
    return { hub, radius: HUB_CLEARANCE, x: p.x, y: p.y, fx: p.x, fy: p.y };
  });
  const hubByName = new Map(hubNodes.map((h) => [h.hub, h]));

  // Start each card next to its first hub, pointing away from the centre, so the simulation has little to undo.
  const cardNodes: CardNode[] = members.map((m, i) => {
    const hub = hubByName.get(m.hubs[0])!;
    const out = Math.atan2(hub.y! - THEMES_CENTRE.y, hub.x! - THEMES_CENTRE.x);
    const spread = (i * 37) % 11 - 5;
    return { id: m.id, x: hub.x! + 92 * Math.cos(out) + spread, y: hub.y! + 92 * Math.sin(out) + spread };
  });

  const links: { source: CardNode; target: HubNode }[] = [];
  members.forEach((m, i) => {
    m.hubs.forEach((hub) => links.push({ source: cardNodes[i], target: hubByName.get(hub)! }));
  });

  const sim = forceSimulation<CardNode | HubNode>([...hubNodes, ...cardNodes])
    .force("link", forceLink(links).distance(LINK_DISTANCE).strength(0.8))
    .force("charge", forceManyBody<CardNode | HubNode>().strength((d) => ("hub" in d ? 0 : -10)))
    .force(
      "collide",
      forceCollide<CardNode | HubNode>((d) => ("hub" in d ? d.radius : CARD_CLEARANCE)),
    )
    .stop();
  for (let i = 0; i < TICKS; i++) sim.tick();

  const hubs = new Map(hubNodes.map((h) => [h.hub, { x: h.x!, y: h.y! }]));
  const cards = new Map(
    cardNodes.map((c) => [
      c.id,
      {
        x: clamp(c.x!, EDGE_PADDING, THEMES_SIZE.width - EDGE_PADDING),
        y: clamp(c.y!, EDGE_PADDING, THEMES_SIZE.height - EDGE_PADDING),
      },
    ]),
  );
  return { hubs, cards };
}

function clamp(v: number, lo: number, hi: number): number {
  return Math.min(hi, Math.max(lo, v));
}
