"use client";
/** Custom React Flow nodes for the Focus canvas: the centre card, a linked card, and a keyword label on each arc. */
import { Handle, Position, type Node, type NodeProps } from "@xyflow/react";
import { motion, useReducedMotion } from "motion/react";
import { memo } from "react";
import { sameData } from "@/components/graph/sameData";
import type { CardData, CentreData, GroupData } from "./focusGraph";
import { RING_BUBBLE_CENTRE_Y, RING_SIZE } from "./focusGraph";
import styles from "./focus.module.css";

const centreHandle = {
  opacity: 0,
  left: "50%",
  top: "50%",
  transform: "translate(-50%, -50%)",
  pointerEvents: "none" as const,
};

/** Linked cards: the edge meets the art bubble's centre, not the middle of the name + bubble box. */
const bubbleHandle = { ...centreHandle, top: RING_BUBBLE_CENTRE_Y };

/** Entry and exit for a node: it fades and scales in on arrival, and out when `leaving` is set. */
function useNodeMotion(leaving: boolean | undefined) {
  const reduced = useReducedMotion();
  return {
    initial: reduced ? false : { opacity: 0, scale: 0.8 },
    animate: leaving ? { opacity: 0, scale: 0.85 } : { opacity: 1, scale: 1 },
    transition: { duration: reduced ? 0 : 0.3 },
  };
}

function CentreNodeView({ data }: NodeProps<Node>) {
  const d = data as unknown as CentreData;
  return (
    <div className={styles.centre} role="img" aria-label={`Centre card: ${d.name}, synergy ${d.score}`}>
      <Handle type="target" position={Position.Top} style={centreHandle} isConnectable={false} />
      {d.art ? (
        // The img sits inside a role="img" group whose label carries the card name, so it needs no alt text.
        // eslint-disable-next-line @next/next/no-img-element
        <img className={`cardback ${styles.centreArt}`} src={d.art} alt="" />
      ) : null}
      <span className={styles.centreName} data-card={d.id}>{d.name}</span>
      <span className={styles.centreStats}>
        Synergy {d.score} · Links {d.links} · Rank {d.rank} / {d.rankOf}
      </span>
      {d.keywords.length > 0 ? (
        <span className={styles.centreKeywords} aria-label="Keywords on this card">
          {d.keywords.map((k) => (
            <span
              key={k.id}
              className={styles.kwChip}
              style={{ background: k.color }}
              title={`${k.name} · ${k.role === "both" ? "enabler and payoff" : k.role}`}
            >
              {k.abbr}
              <span className={styles.kwRole}>{k.role === "enabler" ? "E" : k.role === "payoff" ? "P" : "E/P"}</span>
            </span>
          ))}
        </span>
      ) : null}
      <Handle type="source" position={Position.Bottom} style={centreHandle} isConnectable={false} />
    </div>
  );
}

function FocusCardNodeView({ data }: NodeProps<Node>) {
  const d = data as unknown as CardData;
  const motionProps = useNodeMotion(d.leaving);
  return (
    <motion.div {...motionProps} style={{ width: RING_SIZE.width, height: RING_SIZE.height }}>
      <Handle type="target" position={Position.Top} style={bubbleHandle} isConnectable={false} />
      <button
        type="button"
        className={`nodrag ${styles.ringCard}`}
        aria-label={`${d.name}, synergy ${d.score}, ${d.relation}`}
        data-card={d.id}
        data-card-note={d.relation}
        onClick={d.onSelect}
      >
        <span className={styles.ringName}>{d.name}</span>
        {d.art ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img className={`cardback ${styles.ringAvatar}`} src={d.art} alt="" loading="lazy" style={{ borderColor: d.color }} />
        ) : (
          <span className={styles.ringDot} style={{ background: d.color }} aria-hidden="true" />
        )}
        {d.via.length > 0 ? (
          <span className={styles.viaChips} aria-hidden="true">
            {d.via.slice(0, 2).map((v) => (
              <span key={v.id} className={styles.kwChip} style={{ background: v.color }}>
                {v.abbr}
              </span>
            ))}
          </span>
        ) : null}
      </button>
      <Handle type="source" position={Position.Bottom} style={bubbleHandle} isConnectable={false} />
    </motion.div>
  );
}

function KeywordGroupNodeView({ data }: NodeProps<Node>) {
  const d = data as unknown as GroupData;
  const motionProps = useNodeMotion(d.leaving);
  return (
    <motion.div {...motionProps} style={{ width: "100%", height: "100%" }}>
      <button
        type="button"
        className={`nodrag ${styles.groupLabel}`}
        aria-label={`${d.name} ${d.relation}, ${d.count} cards`}
        aria-pressed={d.on}
        style={{ background: d.on ? d.color : "var(--bg)", borderColor: d.color, color: d.on ? "var(--bg)" : d.color }}
        onClick={d.onPick}
      >
        {d.name}
        {d.relation ? <span className={styles.groupRelation}>{d.relation}</span> : null}
        <span className={styles.groupCount} aria-hidden="true">
          {d.count}
        </span>
      </button>
    </motion.div>
  );
}

export const CentreNode = memo(CentreNodeView, sameData);
export const FocusCardNode = memo(FocusCardNodeView, sameData);
export const KeywordGroupNode = memo(KeywordGroupNodeView, sameData);

/** The node types for the Focus canvas. Defined once, outside the component, so React Flow keeps them. */
export const focusNodeTypes = { centre: CentreNode, card: FocusCardNode, group: KeywordGroupNode };
