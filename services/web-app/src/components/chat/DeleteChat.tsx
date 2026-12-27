"use client";
import { useRef, useState } from "react";
import { ApiError } from "@/api/client";
import { Button } from "@/components/ui";
// The confirmation looks like the Delete deck one; reuse its classes so the two match.
import dialogs from "@/components/ui/DeleteDeckButton.module.css";

export function DeleteChat({ title, onDelete }: { title: string; onDelete: () => Promise<void> }) {
  const dialog = useRef<HTMLDialogElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function confirm() {
    setBusy(true);
    setError("");
    try {
      await onDelete();
      dialog.current?.close();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't delete the conversation.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <button type="button" className={dialogs.textBtn} onClick={() => { setError(""); dialog.current?.showModal(); }}>
        Delete conversation
      </button>
      <dialog ref={dialog} className={dialogs.dialog} aria-labelledby="delete-chat-title">
        <h2 id="delete-chat-title" className={dialogs.title}>Delete this conversation?</h2>
        <p className={dialogs.body}>“{title}” will be gone for everyone who uses this app. It gives no messages back.</p>
        {error ? <p className={dialogs.error} role="alert">{error}</p> : null}
        <div className={dialogs.actions}>
          <Button onClick={() => dialog.current?.close()} disabled={busy}>Cancel</Button>
          <button type="button" className={dialogs.danger} onClick={confirm} disabled={busy}>{busy ? "Deleting…" : "Delete"}</button>
        </div>
      </dialog>
    </>
  );
}
