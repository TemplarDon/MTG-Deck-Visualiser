"use client";
import { useCallback, useEffect, useState } from "react";

export type DeckView = "list" | "cards";
export type CardSize = "s" | "m" | "l";

/** Card widths in px for the Cards view. */
export const CARD_SIZES: { id: CardSize; label: string; width: number }[] = [
  { id: "s", label: "S", width: 130 },
  { id: "m", label: "M", width: 170 },
  { id: "l", label: "L", width: 230 },
];

const VIEW_KEY = "deck-view";
const SIZE_KEY = "deck-card-size";

function readStorage(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

function writeStorage(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // Private mode or blocked storage: the choice just is not remembered.
  }
}

/**
 * List/Cards view (kept in the URL as ?view=cards and in localStorage) and the card size (localStorage).
 * Defaults to Cards and Medium on the first render so server and client markup match; the saved choice is applied after mount.
 */
export function useDeckView() {
  const [view, setViewState] = useState<DeckView>("cards");
  const [size, setSizeState] = useState<CardSize>("m");

  useEffect(() => {
    const fromUrl = new URLSearchParams(window.location.search).get("view");
    const saved = fromUrl ?? readStorage(VIEW_KEY);
    // Restoring a saved choice after mount; the first render must match the server markup.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (saved === "cards" || saved === "list") setViewState(saved);
    const savedSize = readStorage(SIZE_KEY);
    if (savedSize === "s" || savedSize === "m" || savedSize === "l") setSizeState(savedSize);
  }, []);

  const setView = useCallback((next: DeckView) => {
    setViewState(next);
    writeStorage(VIEW_KEY, next);
    const url = new URL(window.location.href);
    if (next === "cards") url.searchParams.set("view", "cards");
    else url.searchParams.delete("view");
    window.history.replaceState(window.history.state, "", url);
  }, []);

  const setSize = useCallback((next: CardSize) => {
    setSizeState(next);
    writeStorage(SIZE_KEY, next);
  }, []);

  return { view, setView, size, setSize };
}
