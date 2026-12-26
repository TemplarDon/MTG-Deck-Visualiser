"use client";
import { useState } from "react";
import type { AnalysedCard } from "@/api/client";

export type TrialCard = { oracle_id: string; name: string };
export type TrialSide = "add" | "cut";
export type Trial = Record<TrialSide, TrialCard[]>;

const storageKey = (deckId: number) => `suggestions-trial-${deckId}`;

/** The saved trial without changes that no longer make sense, for example after a re-import. */
function restore(deckId: number, cards: AnalysedCard[]): Trial {
  const inDeck = new Map(cards.filter((c) => c.board !== "maybe").map((c) => [c.oracle_id, c.board]));
  try {
    const saved = JSON.parse(window.localStorage.getItem(storageKey(deckId)) ?? "{}") as Partial<Trial>;
    return {
      add: (saved.add ?? []).filter((c) => !inDeck.has(c.oracle_id)),
      cut: (saved.cut ?? []).filter((c) => inDeck.get(c.oracle_id) === "main"),
    };
  } catch {
    return { add: [], cut: [] };
  }
}

/**
 * The cards the user is trying to add and cut. The two lists are independent. Kept in this browser only, per
 * deck; the deck itself never changes. Use it after the deck has loaded, never on the server.
 */
export function useTrial(deckId: number, cards: AnalysedCard[]) {
  const [trial, setTrial] = useState<Trial>(() => restore(deckId, cards));

  function save(next: Trial) {
    setTrial(next);
    try {
      window.localStorage.setItem(storageKey(deckId), JSON.stringify(next));
    } catch {
      // Private mode or blocked storage: the trial just is not remembered.
    }
  }

  return {
    trial,
    has: (side: TrialSide, id: string) => trial[side].some((c) => c.oracle_id === id),
    toggle(side: TrialSide, card: TrialCard) {
      const rest = trial[side].filter((c) => c.oracle_id !== card.oracle_id);
      const on = rest.length === trial[side].length;
      save({ ...trial, [side]: on ? [...rest, { oracle_id: card.oracle_id, name: card.name }] : rest });
    },
    clear: () => save({ add: [], cut: [] }),
  };
}

/** The changes as plain text. Each block is a card list that deck sites accept. */
export function changesText(trial: Trial): string {
  const block = (title: string, cards: TrialCard[]) =>
    cards.length ? [`${title}:\n${cards.map((c) => `1 ${c.name}`).join("\n")}`] : [];
  return [...block("Add", trial.add), ...block("Cut", trial.cut)].join("\n\n");
}
