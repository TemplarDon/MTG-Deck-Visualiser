import type { DeckNotes } from "@/api/client";
import { CardText } from "@/components/ui/CardText";

/** What one card does in this deck, or where that note has got to. Draws nothing when the AI is off. */
export function DeckNote({
  notes,
  oracleId,
  className,
  mutedClassName,
}: {
  notes: DeckNotes | undefined;
  oracleId: string;
  className: string;
  mutedClassName: string;
}) {
  if (!notes || notes.status === "off") return null;
  const found = notes.notes.find((n) => n.oracle_id === oracleId);
  if (found) {
    return (
      <p className={className}>
        <CardText text={found.note} />
      </p>
    );
  }
  const waiting = notes.status === "queued" ? "The note for this deck is being written." : (notes.message ?? "No note for this deck.");
  return <p className={mutedClassName}>{waiting}</p>;
}
