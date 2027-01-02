"use client";
import { useState } from "react";
import type { CSSProperties } from "react";
import type { AnalysedCard, HealthCheck } from "@/api/client";
import { StatusWord } from "./StatusWord";
import { healthTone, healthWord } from "./model";
import s from "./deck.module.css";
import { CardText } from "@/components/ui/CardText";

/**
 * The deck checks. Checks that need a look are shown in full. Passing checks fold into one line, such as
 * "7 of 7 checks pass · Cards, Lands, …", with a button to show them (build plan step 7, finding B1).
 */
export function HealthChecks({ health, byId }: { health: HealthCheck[]; byId: Map<string, AnalysedCard> }) {
  const [open, setOpen] = useState(false);
  const passing = health.filter((c) => c.status === "pass");
  const rest = health.filter((c) => c.status !== "pass");
  const shown = open ? health : rest;
  return (
    <section aria-label="Deck checks" className={s.checks}>
      {passing.length > 0 ? (
        <div className={s.passLine}>
          <StatusWord tone="ok">Pass</StatusWord>
          <span className={s.passText}>
            <strong>
              {passing.length} of {health.length} checks pass
            </strong>{" "}
            · {passing.map((c) => c.label).join(", ")}
          </span>
          <button type="button" className={s.passToggle} aria-expanded={open} onClick={() => setOpen((v) => !v)}>
            {open ? "Hide passing checks" : "Show all checks"}
          </button>
        </div>
      ) : null}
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
