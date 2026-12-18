"use client";
/**
 * "Delete deck" button with a confirmation dialog. Calls DELETE /decks/{id}, then onDeleted().
 * Used on My decks (small, per row) and on the Deck page header.
 */
import { useRef, useState } from "react";
import { api, ApiError } from "@/api/client";
import { Button } from "./index";
import s from "./DeleteDeckButton.module.css";

export function DeleteDeckButton({
  deckId,
  deckName,
  onDeleted,
  compact = false,
  kind = "deck",
}: {
  deckId: number;
  deckName: string;
  onDeleted: () => void;
  compact?: boolean;
  /** "import" discards an unfinished import (DELETE /imports/{id}); deckId is then the import id. */
  kind?: "deck" | "import";
}) {
  const noun = kind === "import" ? "import" : "deck";
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function confirmDelete() {
    setBusy(true);
    setError(null);
    try {
      await (kind === "import" ? api.deleteImport(deckId) : api.deleteDeck(deckId));
      dialog.current?.close();
      onDeleted();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : `Couldn't delete the ${noun}.`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button
        type="button"
        className={compact ? s.iconBtn : s.textBtn}
        onClick={() => {
          setError(null);
          dialog.current?.showModal();
        }}
        aria-label={`Delete ${deckName}`}
        title={`Delete ${noun}`}
      >
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
          <path d="M2.5 4h11M6 4V2.5h4V4M4 4l.7 9.5h6.6L12 4M6.5 6.5v4.5M9.5 6.5v4.5" />
        </svg>
        {compact ? null : <span>Delete {noun}</span>}
      </button>
      <dialog ref={dialog} className={s.dialog} aria-labelledby={`del-title-${deckId}`}>
        <h2 id={`del-title-${deckId}`} className={s.title}>Delete {deckName}?</h2>
        <p className={s.body}>
          {kind === "import"
            ? "This discards the unfinished import. The deck on Archidekt is not touched, and you can import the link again later."
            : "This removes the deck, its analysis and its AI reviews from this computer. The deck on Archidekt is not touched, and you can import the link again later."}
        </p>
        {error ? <p className={s.error} role="alert">{error}</p> : null}
        <div className={s.actions}>
          <Button onClick={() => dialog.current?.close()} disabled={busy}>Cancel</Button>
          <button type="button" className={s.danger} onClick={confirmDelete} disabled={busy}>
            {busy ? "Deleting…" : `Delete ${noun}`}
          </button>
        </div>
      </dialog>
    </>
  );
}
