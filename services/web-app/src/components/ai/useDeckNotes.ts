"use client";

import { useEffect } from "react";
import { api } from "@/api/client";
import { useAsync } from "@/components/ui";

const POLL_MS = 5000;

/** The AI's note on each card of a deck. Asking also queues the missing ones, so it polls until they are written. */
export function useDeckNotes(deckId: number, versionId?: number) {
  const { data, loading, reload } = useAsync(() => api.getDeckNotes(deckId), `notes-${deckId}-${versionId ?? ""}`);
  const queued = data?.status === "queued";
  useEffect(() => {
    if (!queued || loading) return;
    const t = window.setTimeout(reload, POLL_MS);
    return () => window.clearTimeout(t);
    // reload is remade every render; the answer arriving is what starts the next wait.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, loading, data]);
  return data;
}
