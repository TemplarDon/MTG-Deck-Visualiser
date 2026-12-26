import { CardText } from "@/components/ui/CardText";
import type { ReasonsState } from "./useReasons";
import s from "./suggestions.module.css";

/** The AI's explanation of one card, or the button that asks for it. Draws nothing when the AI is off. */
export function Reason({ reasons, side, id, name }: { reasons: ReasonsState; side: "add" | "cut"; id: string; name: string }) {
  if (!reasons.on) return null;
  const { text, waiting, failed, error } = reasons.get(side, id);
  if (text) {
    return (
      <p className={s.aiReason}>
        <span className={s.aiLabel}>AI</span> <CardText text={text} />
      </p>
    );
  }
  if (waiting) return <p className={s.aiWaiting} role="status">The AI is writing…</p>;
  const problem = error || (failed ? "The AI couldn't explain this card." : "");
  return (
    <>
      {problem ? <p className={s.aiWaiting} role="alert">{problem}</p> : null}
      {reasons.left > 0 ? (
        <button type="button" className={s.ask} aria-label={`Explain ${name} with AI`} onClick={() => void reasons.ask(side, id)}>
          {problem ? "Ask the AI again" : "Explain with AI"}
        </button>
      ) : null}
    </>
  );
}
