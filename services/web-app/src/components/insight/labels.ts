/** Plain-words labels for the card insight page. Kept in one place so the wording stays consistent. */

const SOURCE_LABELS: Record<string, string> = {
  regex: "Rules text",
  oracle_tag: "Scryfall tag",
  type: "Card type",
  ai: "AI",
};

const ROLE_LABELS: Record<string, string> = {
  enabler: "Enabler",
  payoff: "Payoff",
};

const BOARD_LABELS: Record<string, string> = {
  commander: "Commander",
  main: "Main deck",
  maybe: "Maybeboard or sideboard",
};

/** Where a tag came from, in words. Unknown sources are shown as they are. */
export function sourceLabel(source: string): string {
  return SOURCE_LABELS[source] ?? source;
}

/** "Enabler" or "Payoff". */
export function roleLabel(role: string): string {
  return ROLE_LABELS[role] ?? role;
}

/** "Commander", "Main deck" or "Maybeboard or sideboard". */
export function boardLabel(board: string): string {
  return BOARD_LABELS[board] ?? board;
}
