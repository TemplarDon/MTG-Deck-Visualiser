import { Badge } from "@/components/ui";
import s from "./deck.module.css";

const LEGEND: { kind: string; name: string }[] = [
  { kind: "GC", name: "Game Changer" },
  { kind: "COMBO", name: "Two-card combo" },
  { kind: "MLD", name: "Mass land denial" },
  { kind: "XT", name: "Extra turn" },
];

/** Key for the badges shown on cards. */
export function BadgeLegend() {
  return (
    <div className={s.legend} aria-label="Card badges">
      <span className={s.muted} style={{ width: "100%" }}>
        Card badges
      </span>
      {LEGEND.map((item) => (
        <span key={item.kind} className={s.legendItem}>
          <Badge kind={item.kind} />
          {item.name}
        </span>
      ))}
    </div>
  );
}
