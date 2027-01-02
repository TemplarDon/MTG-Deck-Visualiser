"use client";
/**
 * Small shared UI pieces used by every page.
 */
import { useEffect, useState } from "react";
import type { ButtonHTMLAttributes, CSSProperties, ReactNode } from "react";
import { ApiError, BRACKET_NAMES } from "@/api/client";
import type { KeywordDef } from "@/api/client";
import { KeywordInfo } from "./KeywordInfo";
import { AiKeywordTag, isAiKeyword } from "./AiKeyword";
import { ManaSymbol } from "./ManaSymbol";
export { ManaCost, ManaSymbol } from "./ManaSymbol";
import s from "./ui.module.css";

const MANA: Record<string, { bg: string; fg: string; name: string }> = {
  W: { bg: "var(--mana-w-bg)", fg: "var(--mana-w-fg)", name: "White" },
  U: { bg: "var(--mana-u-bg)", fg: "var(--mana-u-fg)", name: "Blue" },
  B: { bg: "var(--mana-b-bg)", fg: "var(--mana-b-fg)", name: "Black" },
  R: { bg: "var(--mana-r-bg)", fg: "var(--mana-r-fg)", name: "Red" },
  G: { bg: "var(--mana-g-bg)", fg: "var(--mana-g-fg)", name: "Green" },
  C: { bg: "var(--mana-c-bg)", fg: "var(--mana-c-fg)", name: "Colourless" },
};

/** "Black, Red and Green" style text for a colour identity. Empty identity → "Colourless". */
export function colourNames(identity: string[]): string {
  const names = identity.map((c) => MANA[c]?.name ?? c);
  if (names.length === 0) return "Colourless";
  if (names.length === 1) return names[0];
  return `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}`;
}

/**
 * Colour identity as mana symbols. Pass `colors` (e.g. ["B","R","G"]); an empty list shows one C circle.
 * Pass `counts` to show a number beside each circle (pip counts).
 */
export function ManaPips({ colors, counts }: { colors: string[]; counts?: Record<string, number> }) {
  const list = colors.length ? colors : ["C"];
  return (
    <span className={s.pips} role="img" aria-label={colourNames(colors)}>
      {list.map((c) => (
        <span key={c} className={counts ? s.pipWithCount : s.pipBare} style={{ "--pip": MANA[c]?.bg } as CSSProperties}>
          <ManaSymbol symbol={c} size={counts ? 18 : 20} label={false} />
          {counts ? <span className={s.pipCount}>{counts[c] ?? 0}</span> : null}
        </span>
      ))}
    </span>
  );
}

/** "B4 High-Power" chip. Brackets 4 and 5 use the warm style. null → dashed "Not rated". */
export function BracketChip({ bracket }: { bracket: number | null | undefined }) {
  if (bracket == null) return <span className={`${s.chip} ${s.chipNone}`}>Not rated</span>;
  return (
    <span className={`${s.chip} ${bracket >= 4 ? s.chipHigh : s.chipPlain}`}>
      B{bracket} {BRACKET_NAMES[bracket]}
    </span>
  );
}

const BADGE_TITLES: Record<string, string> = {
  GC: "Game Changer",
  COMBO: "Part of a two-card combo",
  MLD: "Mass land denial",
  XT: "Extra turn",
};

/** Bracket badge on a card: GC, COMBO, MLD or XT. */
export function Badge({ kind }: { kind: string }) {
  return (
    <span className={s.badge} title={BADGE_TITLES[kind] ?? kind}>
      {kind === "COMBO" ? "CB" : kind}
    </span>
  );
}

/** Two-letter keyword badge in the keyword's colour, optionally followed by its name. */
export function KeywordBadge({
  keyword,
  showName = true,
  info = showName,
}: {
  keyword: KeywordDef;
  showName?: boolean;
  /** Show the "i" button with the keyword's explanation (default: when the name is shown). */
  info?: boolean;
}) {
  return (
    <span className={s.kw} title={info ? undefined : keyword.definition}>
      <span className={s.kwAbbr} style={{ background: keyword.color }} aria-hidden={showName}>
        {keyword.abbr}
      </span>
      {showName ? <span>{keyword.name}</span> : <span className="visually-hidden">{keyword.name}</span>}
      {isAiKeyword(keyword) ? <AiKeywordTag /> : null}
      {info ? <KeywordInfo keyword={keyword} /> : null}
    </span>
  );
}

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "default"; size?: "large" | "normal" };

export function Button({ variant = "default", size = "normal", className, ...rest }: ButtonProps) {
  const cls = [s.button, variant === "primary" ? s.primary : "", size === "large" ? s.large : "", className ?? ""].join(" ");
  return <button type="button" className={cls} {...rest} />;
}

/** Plain-words error box with an optional retry button. */
export function ErrorState({ error, onRetry, title }: { error: unknown; onRetry?: () => void; title?: ReactNode }) {
  const message = error instanceof ApiError ? error.message : "Something went wrong.";
  return (
    <div className={s.error} role="alert">
      <span className={s.errorTitle}>{title ?? "Couldn't load this"}</span>
      <span>{message}</span>
      {onRetry ? <Button onClick={onRetry}>Try again</Button> : null}
    </div>
  );
}

/**
 * Load data in a client component. `key` must change whenever the request changes (e.g. the deck id).
 *   const { data, error, loading, reload, setData } = useAsync(() => api.getDeck(id), `deck-${id}`);
 */
export function useAsync<T>(fn: () => Promise<T>, key: string) {
  const [tick, setTick] = useState(0);
  const fullKey = `${key}#${tick}`;
  const [state, setState] = useState<{ key: string; data?: T; error?: unknown }>({ key: "" });
  useEffect(() => {
    let alive = true;
    fn().then(
      (d) => alive && setState({ key: fullKey, data: d }),
      (e) => alive && setState((s) => ({ key: fullKey, data: s.data, error: e })),
    );
    return () => {
      alive = false;
    };
    // fn is recreated every render; the request is identified by fullKey.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [fullKey]);
  return {
    data: state.data,
    error: state.key === fullKey ? state.error : undefined,
    loading: state.key !== fullKey,
    setData: (d: T) => setState({ key: fullKey, data: d }),
    reload: () => setTick((t) => t + 1),
  };
}

export { KeywordInfo } from "./KeywordInfo";
export { AiKeywordTag, aiThemeNames, isAiKeyword } from "./AiKeyword";
