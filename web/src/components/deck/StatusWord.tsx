import type { ReactNode } from "react";
import type { Tone } from "./model";
import s from "./deck.module.css";

/** A status word (Pass, Check, Clear, Not legal...) with a tone. The word carries the meaning, not the colour. */
export function StatusWord({ tone, children }: { tone: Tone; children: ReactNode }) {
  const toneClass = tone === "ok" ? s.toneOk : tone === "warn" ? s.toneWarn : s.toneBad;
  return <span className={`${s.status} ${toneClass}`}>{children}</span>;
}
