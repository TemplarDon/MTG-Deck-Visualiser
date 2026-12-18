"use client";
import type { CSSProperties } from "react";
import type { AnalysedCard, Power } from "@/api/client";
import { useCountUp } from "./useCountUp";
import s from "./deck.module.css";

/** Power level: the score, six labelled sub-score bars and how the score was made. Calculated by rules. */
export function PowerPanel({
  power,
  estimate,
  byId,
  intro,
}: {
  power: Power;
  estimate: number;
  byId: Map<string, AnalysedCard>;
  intro: boolean;
}) {
  const shownScore = useCountUp(power.score, { animate: intro });
  return (
    <section className={s.section} aria-labelledby="power-heading">
      <div className={s.spread}>
        <h3 id="power-heading" className={s.h3}>
          Power level
        </h3>
        <span>
          <span className={s.powerNum}>{shownScore.toFixed(1)}</span>
          <span className={s.muted}> / 10</span>
        </span>
      </div>
      <div className={s.subs}>
        {power.subscores.map((sub, i) => {
          const drivers = sub.drivers.map((id) => byId.get(id)?.name ?? id).join(", ");
          return (
            <div key={sub.id} className={s.subRow} title={drivers || undefined}>
              <span className={s.subName}>{sub.name}</span>
              <span className={s.barTrack}>
                <span
                  className={`${s.barFill} ${intro ? s.sweepBar : ""}`}
                  style={{ width: `${sub.value * 10}%`, "--i": i } as CSSProperties}
                />
              </span>
              <span className={s.subValue}>{sub.value.toFixed(1)}</span>
              <span className={s.subWeight}>×{sub.weight}</span>
            </div>
          );
        })}
      </div>
      <p className={s.powerNote}>
        {`Weighted average of six scores from card tags = ${power.raw_score.toFixed(1)}, kept inside Bracket ${estimate}'s band of ${power.band.min}–${power.band.max}. Calculated by fixed rules, not by AI. There is no official power scale, so treat it as a rough guide.`}
      </p>
    </section>
  );
}
