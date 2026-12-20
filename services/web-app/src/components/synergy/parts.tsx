"use client";
/** Small pieces shared by the three Synergy views. */
import type { KeyboardEvent, ReactNode } from "react";
import type { AnalysedCard, KeywordDef } from "@/api/client";
import { AiKeywordTag, KeywordBadge, isAiKeyword } from "@/components/ui";
import styles from "./synergy.module.css";

/** A row that selects a card. Shows the card's other engine keywords as badges. */
export function CardRow({
  card,
  pressed,
  others = [],
  onSelect,
}: {
  card: AnalysedCard;
  pressed: boolean;
  others?: KeywordDef[];
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      className={`${styles.row} ${pressed ? styles.rowPressed : ""}`}
      aria-pressed={pressed}
      data-card={card.oracle_id}
      onClick={onSelect}
    >
      <span className={styles.rowName}>{card.name}</span>
      {others.length > 0 ? (
        <span className={styles.badges}>
          {others.map((k) => (
            <KeywordBadge key={k.id} keyword={k} showName={false} />
          ))}
        </span>
      ) : null}
    </button>
  );
}

/** Plain list of text for screen readers, mirroring an SVG that is drawn with buttons. */
export function MirrorList({ label, items }: { label: string; items: string[] }): ReactNode {
  return (
    <ul className="visually-hidden">
      <li>{label}</li>
      {items.map((item) => (
        <li key={item}>{item}</li>
      ))}
    </ul>
  );
}

/** Coloured keyword chip with the keyword's name. Used in the panel headers and the context bar. */
export function KeywordPill({ keyword }: { keyword: KeywordDef }) {
  return (
    <span className={styles.kwBadgeChip} style={{ background: keyword.color }}>
      {keyword.name}
      {isAiKeyword(keyword) ? <AiKeywordTag /> : null}
    </span>
  );
}

/** Keyboard handler so an SVG <g role="button"> acts on Enter and Space like a real button. */
export function onActivateKey(action: () => void) {
  return (e: KeyboardEvent) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      action();
    }
  };
}
