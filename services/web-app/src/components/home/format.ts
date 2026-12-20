/** Small text helpers for the My decks page. */
import type { DeckSummary } from "@/api/client";

/** "Thu 10 Dec" style day label. */
export function formatDay(date: Date): string {
  return date.toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short" });
}

/** Whole calendar days between two dates (local time). */
function daysBetween(earlier: Date, later: Date): number {
  const a = new Date(earlier.getFullYear(), earlier.getMonth(), earlier.getDate());
  const b = new Date(later.getFullYear(), later.getMonth(), later.getDate());
  return Math.round((b.getTime() - a.getTime()) / 86_400_000);
}

/** "opened today", "opened 1 day ago", "opened N days ago", or "imported <day>" when never opened. */
export function openedText(deck: DeckSummary, now: Date = new Date()): string {
  if (!deck.opened_at) return `imported ${formatDay(new Date(deck.updated_at))}`;
  const days = daysBetween(new Date(deck.opened_at), now);
  if (days <= 0) return "opened today";
  return days === 1 ? "opened 1 day ago" : `opened ${days} days ago`;
}

/** Source label for a deck's site. */
export function sourceLabel(site: string): string {
  if (site === "text") return "Text list";
  return site === "archidekt" ? "Archidekt link" : site;
}

/** Source label for a pending import, from its link. A text list has no link, so its url is empty. */
export function sourceFromUrl(url: string): string {
  if (!url) return "Text list";
  return url.includes("archidekt.com") ? "Archidekt link" : "Link";
}
