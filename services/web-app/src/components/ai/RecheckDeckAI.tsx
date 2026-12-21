"use client";

import { useRef, useState } from "react";
import { api } from "@/api/client";
import { Button, ErrorState } from "@/components/ui";
// The confirmation dialog looks like the Delete deck one; reuse its classes so the two match.
import dialogs from "@/components/ui/DeleteDeckButton.module.css";

/**
 * "Re-check all cards with AI" for the deck. Confirms first, since it sends about 100 cards to the AI again.
 * Starting it calls onStarted, which reloads the deck so its own AI progress line takes over.
 */
export function RecheckDeckAI({ deckId, onStarted }: { deckId: number; onStarted: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api.recheckDeckAI(deckId);
      dialog.current?.close();
      onStarted();
    } catch (e) {
      setError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <Button onClick={() => {
        setError(null);
        dialog.current?.showModal();
      }}>
        Re-check all cards with AI
      </Button>
      <dialog ref={dialog} className={dialogs.dialog} aria-labelledby={`recheck-title-${deckId}`}>
        <h2 id={`recheck-title-${deckId}`} className={dialogs.title}>Re-check all cards with AI?</h2>
        <p className={dialogs.body}>
          The AI reads about 100 cards again, one call per card, and replaces the answers it has stored. It uses
          AI calls and can take several minutes.
        </p>
        {error ? <ErrorState error={error} title="Couldn't start the re-check" /> : null}
        <div className={dialogs.actions}>
          <Button onClick={() => dialog.current?.close()} disabled={busy}>
            Cancel
          </Button>
          <Button variant="primary" onClick={confirm} disabled={busy}>
            {busy ? "Starting…" : "Re-check all cards"}
          </Button>
        </div>
      </dialog>
    </>
  );
}
