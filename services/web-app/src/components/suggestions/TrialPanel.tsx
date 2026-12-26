"use client";
/** The trial list and what it does to the deck: before and after, worked out by the same rules as the deck page. */
import { useState } from "react";
import { api } from "@/api/client";
import type { AnalysedCard, DeckMeasures } from "@/api/client";
import { Button, ErrorState, useAsync } from "@/components/ui";
import { changesText, type useTrial } from "./useTrial";
import s from "./suggestions.module.css";

const MEASURES: { label: string; value: (m: DeckMeasures) => string }[] = [
  { label: "Cards", value: (m) => String(m.total_cards) },
  { label: "Bracket", value: (m) => String(m.bracket) },
  { label: "Game Changers", value: (m) => String(m.game_changers) },
  { label: "Power", value: (m) => m.power.toFixed(1) },
  { label: "Synergy", value: (m) => m.synergy.toFixed(1) },
  { label: "Cards in engine", value: (m) => String(m.engine_cards) },
  { label: "Average mana value", value: (m) => m.avg_mana_value.toFixed(2) },
];

export function TrialPanel({
  deckId,
  cards,
  state,
}: {
  deckId: number;
  cards: AnalysedCard[];
  state: ReturnType<typeof useTrial>;
}) {
  const { trial, toggle, clear, has } = state;
  const add = trial.add.map((c) => c.oracle_id);
  const cut = trial.cut.map((c) => c.oracle_id);
  const empty = add.length + cut.length === 0;
  const result = useAsync(
    () => (empty ? Promise.resolve(null) : api.whatIf(deckId, { add, cut })),
    `what-if-${deckId}-${add.join()}-${cut.join()}`,
  );
  const [copied, setCopied] = useState<{ text: string; ok: boolean } | null>(null);
  const text = changesText(trial);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied({ text, ok: true });
    } catch {
      setCopied({ text, ok: false });
    }
  }

  const others = cards
    .filter((c) => c.board === "main" && !has("cut", c.oracle_id))
    .sort((a, b) => a.name.localeCompare(b.name));
  const data = empty ? null : result.data;
  const problems = data?.after.health.filter((h) => h.status !== "pass") ?? [];

  return (
    <aside id="trial-list" className={s.trial} aria-label="Trial list">
      <h2 className={s.trialTitle}>Trial list</h2>
      {empty ? (
        <p className={s.hint}>Add or cut any cards to see the deck before and after. Nothing here changes your deck.</p>
      ) : null}
      {(["add", "cut"] as const).map((side) =>
        trial[side].length ? (
          <div key={side}>
            <h3 className={s.trialHead}>{side === "add" ? `Add (${add.length})` : `Cut (${cut.length})`}</h3>
            <ul className={s.trialList}>
              {trial[side].map((c) => (
                <li key={c.oracle_id} className={s.trialRow}>
                  <span data-card={c.oracle_id} className={s.trialName}>{c.name}</span>
                  <button type="button" className={s.remove} aria-label={`Remove ${c.name} from the trial list`} onClick={() => toggle(side, c)}>
                    ×
                  </button>
                </li>
              ))}
            </ul>
          </div>
        ) : null,
      )}
      <label className={s.pick}>
        <span>Cut another card</span>
        <select
          value=""
          onChange={(e) => {
            const card = others.find((c) => c.oracle_id === e.target.value);
            if (card) toggle("cut", card);
          }}
        >
          <option value="">Choose from the deck…</option>
          {others.map((c) => (
            <option key={c.oracle_id} value={c.oracle_id}>{c.name}</option>
          ))}
        </select>
      </label>

      {!empty && result.error ? (
        <ErrorState error={result.error} onRetry={result.reload} title="Couldn't compare the deck" />
      ) : null}
      {!empty && !data && !result.error ? <div className="skel" style={{ height: 190 }} aria-label="Comparing" /> : null}
      {data && !result.error ? (
        <div aria-live="polite" aria-busy={result.loading} className={result.loading ? s.stale : undefined}>
          <table className={s.measures}>
            <thead>
              <tr>
                <th scope="col">Measure</th>
                <th scope="col">Now</th>
                <th scope="col">After</th>
              </tr>
            </thead>
            <tbody>
              {MEASURES.map(({ label, value }) => {
                const [now, after] = [value(data.before), value(data.after)];
                return (
                  <tr key={label}>
                    <th scope="row">{label}</th>
                    <td>{now}</td>
                    <td className={now === after ? undefined : s.changed}>{after}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          {problems.length ? (
            <ul className={s.problems}>
              {problems.map((h) => (
                <li key={h.id}>{h.message}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}

      {!empty ? (
        <>
          <div className={s.trialActions}>
            <Button variant="primary" onClick={copy}>Copy the changes</Button>
            <Button onClick={clear}>Clear</Button>
          </div>
          <p className={s.hint} role="status">
            {copied?.text === text
              ? copied.ok
                ? "Copied. Make the changes where you keep the deck, then re-import it here."
                : "Your browser blocked copying."
              : "Your deck isn't changed. Make the changes where you keep it, then re-import it here."}
          </p>
        </>
      ) : null}
    </aside>
  );
}
