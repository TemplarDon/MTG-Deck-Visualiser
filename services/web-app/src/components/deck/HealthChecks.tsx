import type { CSSProperties } from "react";
import type { AnalysedCard, HealthCheck } from "@/api/client";
import { StatusWord } from "./StatusWord";
import { healthTone, healthWord } from "./model";
import s from "./deck.module.css";
import { CardText } from "@/components/ui/CardText";

/** One compact item per health check, with its status word and, when it names cards, a list of them. */
export function HealthChecks({ health, byId }: { health: HealthCheck[]; byId: Map<string, AnalysedCard> }) {
  return (
    <section aria-label="Deck checks" className={s.checks}>
      {health.map((check, i) => (
        <div key={check.id} className={s.check} style={{ "--i": i } as CSSProperties}>
          <span className={`${s.tick} ${check.status === "pass" ? s.burst : ""}`}>
            <StatusWord tone={healthTone(check.status)}>{healthWord(check.status)}</StatusWord>
          </span>
          <div className={s.checkBody}>
            <div className={s.checkLabel}>{check.label}</div>
            <p className={s.checkMsg}>
              <CardText text={check.message} />
            </p>
            {check.oracle_ids.length > 0 ? (
              <details className={s.checkCards}>
                <summary>
                  {check.oracle_ids.length} {check.oracle_ids.length === 1 ? "card" : "cards"}
                </summary>
                <ul>
                  {check.oracle_ids.map((id) => (
                    <li key={id}>
                      <span data-card={id}>{byId.get(id)?.name ?? id}</span>
                    </li>
                  ))}
                </ul>
              </details>
            ) : null}
          </div>
        </div>
      ))}
    </section>
  );
}
