"use client";
/** Choices the owner must make before a list can be visualised: the commander and unclear card names. */
import type { CardCandidate, PendingChoices } from "@/api/client";
import s from "./import.module.css";

/** The picks made so far: card index to the chosen oracle id, or null for "Leave it out". */
export type Picks = Record<number, string | null>;

/** Small card image. The alt text is the card name, per the web rules. */
function Thumb({ card }: { card: CardCandidate }) {
  const src = card.image_uris?.small;
  if (!src) return null;
  // Plain img on purpose: Scryfall URLs are used as-is (see docs/archive/briefs/WEB-COMMON.md).
  // eslint-disable-next-line @next/next/no-img-element
  return <img className={s.thumb} src={src} alt={card.name} loading="lazy" width={44} height={62} />;
}

type Props = {
  pending: PendingChoices;
  commander: string | null;
  onCommander: (oracleId: string) => void;
  picks: Picks;
  onPick: (index: number, oracleId: string | null) => void;
};

export function ChoicesPanel({ pending, commander, onCommander, picks, onPick }: Props) {
  return (
    <section aria-label="Choices to make" className={s.card}>
      {pending.needs_commander ? (
        <fieldset className={s.fieldset}>
          <legend className={`${s.h2} ${s.legend}`}>Which card is the commander?</legend>
          <div className={s.choiceList}>
            {pending.commander_candidates.map((c) => (
              <label key={c.oracle_id} className={s.choice}>
                <input
                  className={s.radio}
                  type="radio"
                  name="commander"
                  value={c.oracle_id}
                  checked={commander === c.oracle_id}
                  onChange={() => onCommander(c.oracle_id)}
                />
                <Thumb card={c} />
                <span className={s.choiceText}>
                  <span>{c.name}</span>
                  {c.type_line ? <span className={s.choiceSub}>{c.type_line}</span> : null}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
      ) : null}

      {pending.unresolved.map((u) => {
        const group = `pick-${u.index}`;
        const hint =
          u.status === "ambiguous"
            ? "More than one card matches. Pick one."
            : "No card with this name was found. Pick a match or leave it out.";
        return (
          <fieldset key={u.index} className={s.fieldset}>
            <legend className={s.legend}>{u.name}</legend>
            <p className={s.hint}>{hint}</p>
            <div className={s.choiceList}>
              {u.candidates.map((c) => (
                <label key={c.oracle_id} className={s.choice}>
                  <input
                    className={s.radio}
                    type="radio"
                    name={group}
                    value={c.oracle_id}
                    checked={picks[u.index] === c.oracle_id}
                    onChange={() => onPick(u.index, c.oracle_id)}
                  />
                  <Thumb card={c} />
                  <span className={s.choiceText}>
                    <span>{c.name}</span>
                    {c.type_line ? <span className={s.choiceSub}>{c.type_line}</span> : null}
                  </span>
                </label>
              ))}
              <label className={s.choice}>
                <input
                  className={s.radio}
                  type="radio"
                  name={group}
                  value=""
                  checked={u.index in picks && picks[u.index] === null}
                  onChange={() => onPick(u.index, null)}
                />
                <span>Leave it out</span>
              </label>
            </div>
          </fieldset>
        );
      })}
    </section>
  );
}
