"use client";
/** Custom React Flow nodes for the Themes canvas, drawn as a constellation: a theme hub is a named star in the theme's
 *  colour, and a card is its art or a dot, name on demand (build plan step 9). */
import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { motion, useReducedMotion } from "motion/react";
import { memo } from "react";
import { sameData } from "@/components/graph/sameData";
import type { CardData, HubData } from "./themeGraph";
import { CARD_SIZE } from "./themeGraph";
import { AiKeywordTag } from "@/components/ui/AiKeyword";
import styles from "./themes.module.css";

/** Edges attach at the node centre; the handles themselves are invisible. */
const centreHandle = {
  opacity: 0,
  left: "50%",
  top: "50%",
  transform: "translate(-50%, -50%)",
  pointerEvents: "none" as const,
};

function HubNodeView({ data }: NodeProps<Node>) {
  const d = data as unknown as HubData;
  const reduced = useReducedMotion();
  return (
    <motion.div
      className={d.active ? `${styles.hub} ${styles.hubOn}` : styles.hub}
      style={{ width: "100%", height: "100%" }}
      initial={reduced ? false : { opacity: 0, scale: 0.8 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: reduced ? 0 : 0.35, delay: reduced ? 0 : d.index * 0.03 }}
    >
      <Handle type="target" position={Position.Top} style={centreHandle} isConnectable={false} />
      <button
        type="button"
        className={`nodrag ${styles.hubButton}`}
        aria-label={`${d.name}, ${d.count} cards`}
        aria-pressed={d.active}
        onClick={d.onSelect}
      >
        <svg className={styles.hubStar} width="26" height="26" viewBox="0 0 24 24" aria-hidden="true" style={{ color: d.color }}>
          <path d="M12 0 14.6 9.4 24 12 14.6 14.6 12 24 9.4 14.6 0 12 9.4 9.4Z" fill="currentColor" />
        </svg>
        <span className={styles.hubName}>{d.name}</span>
        {d.ai ? <AiKeywordTag /> : null}
        <span className={styles.hubCount} aria-hidden="true">
          {d.count}
        </span>
      </button>
      <Handle type="source" position={Position.Bottom} style={centreHandle} isConnectable={false} />
    </motion.div>
  );
}

function CardNodeView({ data }: NodeProps<Node>) {
  const d = data as unknown as CardData;
  const reduced = useReducedMotion();
  const ring = d.selected
    ? `0 0 0 3px var(--text-strong)`
    : d.second
      ? `0 0 0 3px ${d.second}`
      : undefined;
  return (
    <motion.div
      className={`${styles.cardNode} ${d.showName ? styles.showName : ""}`}
      initial={reduced ? false : { opacity: 0, scale: 0.6 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: reduced ? 0 : 0.3, delay: reduced ? 0 : d.index * 0.015 }}
      style={{ width: CARD_SIZE, height: CARD_SIZE }}
    >
      <Handle type="target" position={Position.Top} style={centreHandle} isConnectable={false} />
      <button
        type="button"
        className={`nodrag ${styles.cardButton}`}
        aria-label={d.name}
        aria-pressed={d.selected}
        data-card={d.id}
        onClick={d.onSelect}
      >
        {d.art ? (
          // Card art from Scryfall: the button's aria-label carries the name, so the image needs no alt text.
          // eslint-disable-next-line @next/next/no-img-element
          <img
            className={`cardback ${styles.avatar}`}
            src={d.art}
            alt=""
            loading="lazy"
            style={{ borderColor: d.color, boxShadow: ring }}
          />
        ) : (
          <span className={styles.dot} style={{ background: d.color, boxShadow: ring }} aria-hidden="true" />
        )}
      </button>
      <span className={styles.cardLabel} aria-hidden="true">
        {d.name}
      </span>
      <Handle type="source" position={Position.Bottom} style={centreHandle} isConnectable={false} />
    </motion.div>
  );
}

export const HubNode = memo(HubNodeView, sameData);
export const CardNode = memo(CardNodeView, sameData);

/** The node types for the Themes canvas. Defined once, outside the component, so React Flow keeps them. */
export const themeNodeTypes = { hub: HubNode, card: CardNode };
