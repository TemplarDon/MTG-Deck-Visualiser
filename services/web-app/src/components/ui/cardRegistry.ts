/**
 * What the hover card preview knows: pictures of the cards seen so far, keyed by oracle id.
 * Any element with data-card={oracleId} shows the full card on hover (see CardPreview.tsx).
 * Canvas graphs have no element per card, so they call hoverCard() instead.
 */
type Images = { normal?: string; large?: string; small?: string } | null | undefined;
export type PreviewCard = { oracle_id: string; name: string; image_uris?: unknown };

const byId = new Map<string, { name: string; url: string }>();
const idByName = new Map<string, string>();
let namePattern: RegExp | null = null;

/** Safe to call on every render: a card already known is skipped. */
export function registerCards(cards: readonly PreviewCard[]) {
  for (const c of cards) {
    if (byId.has(c.oracle_id)) continue;
    const u = c.image_uris as Images;
    const url = u?.normal ?? u?.large ?? u?.small;
    if (!url) continue;
    byId.set(c.oracle_id, { name: c.name, url });
    idByName.set(c.name, c.oracle_id);
    namePattern = null;
  }
}

export function cardPicture(oracleId: string) {
  return byId.get(oracleId);
}

/** Splits running text into plain parts and known card names, longest name first. */
export function splitCardNames(text: string): (string | { id: string; name: string })[] {
  if (idByName.size === 0) return [text];
  if (!namePattern) {
    const names = [...idByName.keys()]
      .sort((a, b) => b.length - a.length)
      .map((n) => n.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    namePattern = new RegExp(`(?<![\\p{L}\\p{N}])(${names.join("|")})(?![\\p{L}\\p{N}])`, "u");
  }
  // split() with one capture group puts the names at the odd positions.
  return text.split(namePattern).map((part, i) => (i % 2 ? { id: idByName.get(part)!, name: part } : part));
}

export const CARD_HOVER_EVENT = "card-hover";
export type CardHover = { id: string; note?: string } | null;

/** Shows the preview beside the pointer (null hides it). For canvas graphs only. */
export function hoverCard(id: string | null, note?: string) {
  window.dispatchEvent(new CustomEvent<CardHover>(CARD_HOVER_EVENT, { detail: id ? { id, note } : null }));
}
