"use client";

import { useEffect, useState } from "react";
import { api } from "@/api/client";
import type { SuggestionReason } from "@/api/client";
import { useAsync } from "@/components/ui";

const POLL_MS = 3000;

export type ReasonsState = ReturnType<typeof useReasons>;

/** The AI explanations of one deck's suggestions. Nothing is sent to the AI until `ask` is called. */
export function useReasons(deckId: number) {
  const { data, loading, reload, setData } = useAsync(() => api.getSuggestionReasons(deckId), `reasons-${deckId}`);
  const [asking, setAsking] = useState<string[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const queued = data?.reasons.some((r) => r.status === "queued") ?? false;

  useEffect(() => {
    if (!queued || loading) return;
    const t = window.setTimeout(reload, POLL_MS);
    return () => window.clearTimeout(t);
    // reload is remade every render; the answer arriving is what starts the next wait.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [queued, loading, data]);

  const ask = async (side: SuggestionReason["side"], oracleId: string) => {
    const key = `${side}-${oracleId}`;
    setAsking((a) => [...a, key]);
    setErrors((e) => ({ ...e, [key]: "" }));
    try {
      setData(await api.askSuggestionReason(deckId, { oracle_id: oracleId, side }));
      reload(); // drops an answer to an earlier question that is still on its way
    } catch (e) {
      setErrors((all) => ({ ...all, [key]: e instanceof Error ? e.message : "Couldn't ask the AI." }));
    } finally {
      setAsking((a) => a.filter((k) => k !== key));
    }
  };

  return {
    /** False while loading, when the AI is off, and when its service can't be reached: the page then shows no AI. */
    on: data?.status === "on",
    left: data?.left ?? 0,
    limit: data?.daily_limit ?? 0,
    message: data?.message,
    ask,
    get: (side: SuggestionReason["side"], oracleId: string) => {
      const key = `${side}-${oracleId}`;
      const found = data?.reasons.find((r) => r.side === side && r.oracle_id === oracleId);
      return { text: found?.text, waiting: asking.includes(key) || found?.status === "queued", failed: found?.status === "failed", error: errors[key] };
    },
  };
}
