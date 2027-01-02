/**
 * Mana symbols drawn here as simple glyphs (sun, drop, skull, flame, tree, diamond) on the mana colours, so they need
 * no download and work offline. Generic and numbered costs are a number on the colourless disc. Build plan step 4.
 */
import type { CSSProperties, ReactNode } from "react";
import s from "./ui.module.css";

const COLOURS: Record<string, { bg: string; fg: string; name: string }> = {
  W: { bg: "var(--mana-w-bg)", fg: "var(--mana-w-fg)", name: "white" },
  U: { bg: "var(--mana-u-bg)", fg: "var(--mana-u-fg)", name: "blue" },
  B: { bg: "var(--mana-b-bg)", fg: "var(--mana-b-fg)", name: "black" },
  R: { bg: "var(--mana-r-bg)", fg: "var(--mana-r-fg)", name: "red" },
  G: { bg: "var(--mana-g-bg)", fg: "var(--mana-g-fg)", name: "green" },
  C: { bg: "var(--mana-c-bg)", fg: "var(--mana-c-fg)", name: "colourless" },
};

const RAYS = Array.from({ length: 8 }, (_, i) => {
  const a = (i * Math.PI) / 4;
  const p = (r: number, da = 0) => `${(12 + r * Math.cos(a + da)).toFixed(2)} ${(12 + r * Math.sin(a + da)).toFixed(2)}`;
  return `M${p(6.2, -0.22)} L${p(9.2)} L${p(6.2, 0.22)} Z`;
}).join(" ");

function Glyph({ c }: { c: string }): ReactNode {
  switch (c) {
    case "W":
      return (
        <>
          <circle cx="12" cy="12" r="4.4" />
          <path d={RAYS} />
        </>
      );
    case "U":
      return <path d="M12 3.6C12 3.6 6.4 10.6 6.4 14.6a5.6 5.6 0 0 0 11.2 0C17.6 10.6 12 3.6 12 3.6Z" />;
    case "B":
      return (
        <>
          <path d="M12 4.5a6.3 6.3 0 0 0-6.3 6.3c0 2.3 1.2 3.8 2.6 4.6V19h7.4v-3.6c1.4-.8 2.6-2.3 2.6-4.6A6.3 6.3 0 0 0 12 4.5Z" />
          <circle cx="9.5" cy="11.3" r="1.6" fill="var(--pip)" />
          <circle cx="14.5" cy="11.3" r="1.6" fill="var(--pip)" />
          <path d="M10.6 16.2v2.6M13.4 16.2v2.6" stroke="var(--pip)" strokeWidth="0.9" />
        </>
      );
    case "R":
      return <path d="M12.2 3.4c.9 3.3 5 5.4 5 10.1a5.2 5.2 0 0 1-10.4 0c0-3 2-4.1 2.6-6.2 1 1.4 1.5 2.5 2 3 1-2 1.2-4.4.8-6.9Z" />;
    case "G":
      return (
        <>
          <circle cx="12" cy="8.6" r="4" />
          <circle cx="8.4" cy="11.8" r="3.3" />
          <circle cx="15.6" cy="11.8" r="3.3" />
          <path d="M10.9 12h2.2v7.2h-2.2z" />
        </>
      );
    default:
      return <path d="M12 5.2 18.8 12 12 18.8 5.2 12Z" fill="none" stroke="currentColor" strokeWidth="1.8" />;
  }
}

/** One mana symbol. `symbol` is W U B R G C, a number, X, or a hybrid like "G/U" (drawn as its first colour). */
export function ManaSymbol({ symbol, size = 20, label = true }: { symbol: string; size?: number; label?: boolean }) {
  const sym = symbol.toUpperCase();
  const first = sym.split("/")[0];
  const colour = COLOURS[first];
  const style = { width: size, height: size, "--pip": (colour ?? COLOURS.C).bg } as CSSProperties;
  const name = colour ? `${colour.name}${sym.includes("/") ? " hybrid" : ""}` : sym;
  const a11y = label ? { role: "img", "aria-label": name } : { "aria-hidden": true };
  if (!colour) {
    return (
      <span className={s.symbol} style={{ ...style, background: COLOURS.C.bg, color: COLOURS.C.fg, fontSize: size * 0.58 }} {...a11y}>
        {sym}
      </span>
    );
  }
  return (
    <span className={s.symbol} style={{ ...style, background: colour.bg, color: colour.fg }} {...a11y}>
      <svg viewBox="0 0 24 24" width={size * 0.82} height={size * 0.82} fill="currentColor" aria-hidden="true">
        <Glyph c={first} />
      </svg>
    </span>
  );
}

/** A mana cost such as "{2}{G}{U}" as symbols. Text without braces is shown as it is. */
export function ManaCost({ cost, size = 18 }: { cost: string; size?: number }) {
  const parts = cost.match(/\{[^}]+\}|[^{]+/g) ?? [];
  return (
    <span className={s.cost} aria-label={`Mana cost ${cost}`} role="img">
      {parts.map((p, i) =>
        p.startsWith("{") ? <ManaSymbol key={i} symbol={p.slice(1, -1)} size={size} label={false} /> : <span key={i}>{p}</span>,
      )}
    </span>
  );
}
