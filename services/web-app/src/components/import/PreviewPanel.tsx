"use client";
import type { ReactNode } from "react";
/** The right-hand panel: fetching skeleton, the deck preview, or the empty prompt. */
import type { Import } from "@/api/client";
import { colourNames } from "@/components/ui";
import { plural } from "./format";
import s from "./import.module.css";
import { registerCards } from "@/components/ui/cardRegistry";
import { CardText } from "@/components/ui/CardText";

type Props = { fetching: boolean; imp: Import | null };

function Skeleton() {
  return (
    <div role="status" className={s.skeletonBox}>
      <div className={`skel ${s.skelLine}`} />
      <div className={`skel ${s.skelBlock}`} />
      <div className={`skel ${s.skelBlock}`} />
      <p className={s.muted}>Reading the deck and matching cards. Usually a few seconds.</p>
    </div>
  );
}

/** One line of the preview: label on the left, value on the right. */
function Row({ label, value, tone }: { label: string; value: string; tone: "ok" | "warn" | "plain" | "dim" }) {
  const toneClass = { ok: s.ok, warn: s.warn, plain: s.plainValue, dim: s.dimValue }[tone];
  return (
    <div className={s.row}>
      <span className={s.rowLabel}>{label}</span>
      <span className={toneClass}>{value}</span>
    </div>
  );
}

function Preview({ imp }: { imp: Import }) {
  const p = imp.preview;
  if (!p) return null;
  const gc = p.game_changers;
  const combos = p.two_card_combos;
  const lines = p.line_count ?? p.matched_count;
  const commanderNames = p.commanders.map((c) => c.name).join(" & ");
  const needsCommander = imp.status === "needs_input" && p.commanders.length === 0;
  registerCards([...p.commanders, ...p.game_changers]);

  return (
    <>
      <div className={s.deckBlock}>
        <div className={s.deckName}>{p.deck_name}</div>
        <div className={s.deckSub}>
          {needsCommander
            ? "Commander: not chosen yet"
            : <CardText text={`Commander: ${commanderNames} · ${colourNames(p.color_identity)}`} />}
        </div>
      </div>

      <div className={s.rows}>
        <Row label="Cards" value={`${p.card_count} / 100`} tone={p.card_count === 100 ? "ok" : "warn"} />
        <Row
          label="Printings matched"
          value={`${p.matched_count} of ${lines}`}
          tone={p.matched_count === lines ? "ok" : "warn"}
        />
        {needsCommander ? (
          <Row label="Colour identity" value="Set by the commander" tone="dim" />
        ) : p.off_color_count > 0 ? (
          <Row label="Colour identity" value={`${p.off_color_count} cards outside`} tone="warn" />
        ) : (
          <Row label="Colour identity" value={`${p.color_identity.join(" ") || "C"} · all fit`} tone="plain" />
        )}
        {p.maybe_count > 0 ? <Row label="Maybeboard" value={`${p.maybe_count} kept aside`} tone="dim" /> : null}
      </div>

      <div className={s.signals}>
        <div className={s.signalsTitle}>Bracket signals found</div>
        <div className={s.chipRow}>
          {gc.length > 0 ? (
            <span className={`${s.chip} ${s.chipGc}`} title={gc.map((c) => c.name).join(", ")}>
              <span className={s.abbr}>GC</span>
              {plural(gc.length, "Game Changer")}
            </span>
          ) : null}
          {combos > 0 ? (
            <span className={`${s.chip} ${s.chipCb}`}>
              <span className={s.abbr}>CB</span>
              {plural(combos, "two-card combo")}
            </span>
          ) : null}
          {gc.length === 0 && combos === 0 ? (
            <span className={`${s.chip} ${s.chipNone}`}>No Game Changers or two-card combos</span>
          ) : null}
        </div>
      </div>
      <p className={s.rulesNote}>Bracket and power are calculated by rules, not by AI.</p>
    </>
  );
}

/** Shows what the owner's link is, or the state the page is in. */
export function PreviewPanel({ fetching, imp, children }: Props & { children?: ReactNode }) {
  // A pasted list has source "text" and no link. Otherwise the deck came from Archidekt, the only supported site.
  const title = fetching
    ? "Fetching"
    : imp?.preview
      ? imp.source === "text"
        ? "Found in your list"
        : "Found on Archidekt"
      : "No deck yet";
  return (
    <section aria-live="polite" className={s.panel} aria-label="Deck preview">
      <div className={s.panelTitle}>{title}</div>
      {fetching ? (
        <Skeleton />
      ) : imp?.preview ? (
        <Preview imp={imp} />
      ) : (
        <p className={s.muted}>
          Paste an Archidekt deck link and press Fetch deck, or paste a list and press Read list, to see the preview
          here.
        </p>
      )}
      {children}
    </section>
  );
}

