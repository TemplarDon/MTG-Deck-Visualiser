/** Rules and wording helpers for the Import page. Pure functions, no React. */
import { ApiError } from "@/api/client";
import type { ImportPreview } from "@/api/client";

/** Shown when the app's server (or Docker behind it) doesn't answer. */
export const SERVER_DOWN = "The app's server isn't responding. Check that Docker is running.";

/** Shown when the server reports an import as failed without a message. */
export const FAILED_TEXT = "This deck couldn't be read.";

/** Largest list (file or pasted text) the page will read, in bytes. */
export const MAX_LIST_BYTES = 100 * 1024;

/** Shown when a chosen file or pasted list is over MAX_LIST_BYTES. */
export const LIST_TOO_BIG = "That list is over 100 KB. Split it into smaller lists and try again.";

/** Whether a list is within the size limit. */
export function listFits(text: string): boolean {
  return new TextEncoder().encode(text).length <= MAX_LIST_BYTES;
}

/** A problem to show under the input tabs. `retry` adds a Try again button. */
export type ImportIssue = { title?: string; message: string; retry?: boolean };

/** The optional intent questions. Each answer is null until the owner picks one. */
export type Answers = {
  win_turn: string | null;
  is_cedh: boolean | null;
  combo_timing: string | null;
};

export const NO_ANSWERS: Answers = { win_turn: null, is_cedh: null, combo_timing: null };

/** "Moxfield links aren't supported yet", "EDHREC links can't be imported", and so on. */
export function unsupportedTitle(site?: string): string {
  if (site === "edhrec") return "EDHREC links can't be imported";
  if (!site) return "Links from this site aren't supported yet";
  return `${site.charAt(0).toUpperCase()}${site.slice(1)} links aren't supported yet`;
}

/** Turns any error from the API client into text for the page. */
export function importIssue(e: unknown): ImportIssue {
  // status 0 is a network failure; 5xx means the server is down or broken.
  if (e instanceof ApiError && e.status > 0 && e.status < 500) {
    if (e.code === "unsupported_site") return { title: unsupportedTitle(e.site), message: e.message };
    return { message: e.message };
  }
  return { message: SERVER_DOWN, retry: true };
}

/** "1 Game Changer", "4 Game Changers", "2 two-card combos". */
export function plural(n: number, word: string, pluralWord: string = `${word}s`): string {
  return `${n} ${n === 1 ? word : pluralWord}`;
}

/** The bracket picked before the owner chooses one: the Archidekt setting, or "?" (Not sure). */
export function initialTarget(preview?: ImportPreview | null): { target: string; prefilled: boolean } {
  const edh = preview?.edh_bracket;
  return edh != null ? { target: String(edh), prefilled: true } : { target: "?", prefilled: false };
}

/**
 * Warning for a target below Bracket 4 when the list has 4+ Game Changers or a two-card combo.
 * Returns null when no warning applies.
 */
export function bracketWarning(target: string, preview: ImportPreview): string | null {
  if (target === "?" || Number(target) >= 4) return null;
  const gc = preview.game_changers.length;
  const combos = preview.two_card_combos;
  if (gc < 4 && combos === 0) return null;
  const parts: string[] = [];
  if (gc >= 4) parts.push(plural(gc, "Game Changer"));
  if (combos > 0) parts.push(plural(combos, "two-card combo"));
  return `This list has ${parts.join(" and ")}, which puts it in Bracket 4.`;
}
