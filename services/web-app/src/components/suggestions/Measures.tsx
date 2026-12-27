import type { DeckMeasures } from "@/api/client";
import s from "./suggestions.module.css";

const MEASURES: { label: string; value: (m: DeckMeasures) => string }[] = [
  { label: "Cards", value: (m) => String(m.total_cards) },
  { label: "Bracket", value: (m) => String(m.bracket) },
  { label: "Game Changers", value: (m) => String(m.game_changers) },
  { label: "Power", value: (m) => m.power.toFixed(1) },
  { label: "Synergy", value: (m) => m.synergy.toFixed(1) },
  { label: "Cards in engine", value: (m) => String(m.engine_cards) },
  { label: "Known combos", value: (m) => String(m.combos) },
  { label: "Average mana value", value: (m) => m.avg_mana_value.toFixed(2) },
];

/** The deck before and after a set of changes, and what is wrong with it after. Used by the trial list and the chat. */
export function Measures({ before, after }: { before: DeckMeasures; after: DeckMeasures }) {
  const problems = after.health.filter((h) => h.status !== "pass");
  return (
    <>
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
            const [now, then] = [value(before), value(after)];
            return (
              <tr key={label}>
                <th scope="row">{label}</th>
                <td>{now}</td>
                <td className={now === then ? undefined : s.changed}>{then}</td>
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
    </>
  );
}
