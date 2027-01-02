import type { CSSProperties } from "react";
import type { AnalysedCard, HealthCheck } from "@/api/client";
import { StatusWord } from "./StatusWord";
import { healthTone, healthWord } from "./model";
import s from "./deck.module.css";
import { CardText } from "@/components/ui/CardText";

/** "✓ 7 of 7 checks pass" with a Show button, on the themes line (canvas v6 Deck board). */
export function ChecksSummary({ health, open, onToggle }: { health: HealthCheck[]; open: boolean; onToggle: () => void }) {
  if (!health.length) return null;
  const passing = health.filter((c) => c.status === "pass").length;
  const all = passing === health.length;
  return (
    <div className={s.checkSummary}>
      <span className={all ? s.checkSummaryOk : s.checkSummaryWarn}>
        <span aria-hidden="true">{all ? "✓" : "▲"}</span> {passing} of {health.length} checks pass
      </span>
      <button type="button" className={s.passToggle} aria-expanded={open} aria-controls="deck-checks" onClick={onToggle}>
        {open ? "Hide" : "Show"}
      </button>
    </div>
  );
}

/**
 * The deck checks in full. Checks that need a look always show; passing checks only after Show (finding B1).
 * Nothing shows when every check passes and Show is off.
 */
export function HealthChecks({ health, byId, showPassing }: { health: HealthCheck[]; byId: Map<string, AnalysedCard>; showPassing: boolean }) {
  const shown = showPassing ? health : health.filter((c) => c.status !== "pass");
  if (!shown.length) return null;
  return (
    <section aria-label="Deck checks" id="deck-checks" className={s.checks}>
      {shown.map((check, i) => (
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
