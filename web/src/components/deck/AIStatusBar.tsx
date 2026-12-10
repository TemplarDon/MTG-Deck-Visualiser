import type { AIStatus } from "@/api/client";
import s from "./ai.module.css";

/**
 * Line under the header that says what the AI is doing with this deck. Hidden when the AI is ready.
 * Busy states show a progress bar; off, over-budget and failed states show one plain sentence.
 */
export function AIStatusBar({ ai }: { ai: AIStatus | undefined }) {
  if (!ai || ai.state === "ready") return null;

  if (ai.state === "queued" || ai.state === "running") {
    const pct = ai.cards_total > 0 ? Math.round((ai.cards_done / ai.cards_total) * 100) : 0;
    return (
      <div className={s.statusBar} role="status" aria-live="polite">
        <span>
          AI is reading your cards… {ai.cards_done} of {ai.cards_total}
        </span>
        <div className={s.progressTrack} aria-hidden="true">
          <span className={s.progressFill} style={{ width: `${pct}%` }} />
        </div>
      </div>
    );
  }

  if (ai.state === "off") {
    return (
      <div className={s.statusBar}>
        <span className={s.muted}>AI is off. Add an API key to .env to turn it on.</span>
      </div>
    );
  }

  if (ai.state === "over_budget") {
    return (
      <div className={`${s.statusBar} ${s.statusWarn}`} role="status">
        This month&apos;s AI budget is used up. Results already made still show.
      </div>
    );
  }

  return (
    <div className={`${s.statusBar} ${s.statusWarn}`} role="status">
      {ai.message ?? "The AI could not finish reading this deck."}
    </div>
  );
}
