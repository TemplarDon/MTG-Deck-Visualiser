/**
 * The deck tint: one chart colour per deck, from its commander's colour identity (canvas v6, "Each deck gets its own
 * colour"). One or two colours: the colour with the most pips in the deck's mana costs (the first in WUBRG order when
 * the pips aren't known yet or tie). Three or more: a muted gold, kept apart from the starlight gold of buttons.
 * Colourless: silver. Values match the --mana-*-bg tokens.
 */
import { useEffect, useSyncExternalStore } from "react";

const MANA: Record<string, string> = {
  W: "#f3e7b8",
  U: "#9cc3ec",
  B: "#c7bfb5",
  R: "#f2a184",
  G: "#9ed3ae",
};
const MULTI = "#dcc58c";
const COLOURLESS = "#d5d1c8";

export type Pips = Partial<Record<string, number>>;

export function deckTint(colors: string[], pips?: Pips): string {
  const known = ["W", "U", "B", "R", "G"].filter((c) => colors.map((x) => x.toUpperCase()).includes(c));
  if (known.length === 0) return COLOURLESS;
  if (known.length >= 3) return MULTI;
  const top = [...known].sort((a, b) => (pips?.[b] ?? 0) - (pips?.[a] ?? 0))[0];
  return MANA[top];
}

// Every deck page loads the deck, with its pip counts; the deck bar, which only has the colour identity, reads them here.
const pipsByDeck = new Map<number, Pips>();
const listeners = new Set<() => void>();

function rememberPips(deckId: number, pips: Pips | undefined) {
  if (!pips || pipsByDeck.get(deckId) === pips) return;
  pipsByDeck.set(deckId, pips);
  listeners.forEach((l) => l());
}

export function useDeckPips(deckId: number): Pips | undefined {
  return useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => pipsByDeck.get(deckId),
    () => undefined,
  );
}

/** Call on every page that loads the deck, so the deck bar can pick the tint from the pips. */
export function useRememberPips(deckId: number, pips: Pips | undefined) {
  useEffect(() => rememberPips(deckId, pips), [deckId, pips]);
}
