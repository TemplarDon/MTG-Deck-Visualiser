"use client";

import { useEffect, useRef, useState } from "react";
import { api } from "@/api/client";
import type { AIStatus } from "@/api/client";
import { AIStatusBar } from "@/components/deck/AIStatusBar";
import { Button, ErrorState } from "@/components/ui";

const POLL_MS = 5000;

/**
 * "Re-check with AI" for one card. Asks the AI to read the card again, shows the same progress line as the deck
 * page while the card pass runs, and calls onDone when it has finished so the card's data can be read again.
 */
export function RecheckCardAI({
  deckId,
  oracleId,
  onDone,
  className,
}: {
  deckId: number;
  oracleId: string;
  onDone: () => void;
  className?: string;
}) {
  const [status, setStatus] = useState<AIStatus | null>(null);
  const [starting, setStarting] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [tick, setTick] = useState(0);
  // The latest onDone, so the poll below never waits on a new callback identity.
  const done = useRef(onDone);
  useEffect(() => {
    done.current = onDone;
  }, [onDone]);
  const busy = status?.state === "queued" || status?.state === "running";

  // While the card pass runs, read the deck's AI status every few seconds; when it is no longer busy, the card is read again.
  useEffect(() => {
    if (!busy) return;
    const t = window.setTimeout(() => {
      api.getDeck(deckId).then(
        (deck) => {
          const ai = deck.ai;
          if (ai && (ai.state === "queued" || ai.state === "running")) {
            setStatus(ai);
          } else {
            setStatus(null);
            done.current();
          }
        },
        () => setTick((n) => n + 1),
      );
    }, POLL_MS);
    return () => window.clearTimeout(t);
  }, [busy, deckId, status, tick]);

  async function start() {
    setStarting(true);
    setError(null);
    try {
      const next = await api.recheckCardAI(deckId, oracleId);
      setStatus(next);
      if (next.state === "ready") done.current();
    } catch (e) {
      setError(e);
    } finally {
      setStarting(false);
    }
  }

  return (
    <div className={className}>
      <div>
        <Button onClick={start} disabled={starting || busy}>
          {starting ? "Starting…" : "Re-check with AI"}
        </Button>
      </div>
      <AIStatusBar ai={status ?? undefined} />
      {error ? <ErrorState error={error} title="Couldn't start the AI check" /> : null}
    </div>
  );
}
