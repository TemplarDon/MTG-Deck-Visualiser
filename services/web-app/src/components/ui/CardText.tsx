import { splitCardNames } from "./cardRegistry";

/** Running text (an AI note, a rule's detail) where each known card name shows the card on hover. */
export function CardText({ text }: { text: string }) {
  return (
    <>
      {splitCardNames(text).map((part, i) =>
        typeof part === "string" ? (
          part
        ) : (
          <span key={i} data-card={part.id}>
            {part.name}
          </span>
        ),
      )}
    </>
  );
}
