"use client";
/**
 * One keyword in the map: a pill with the full name, the card count and the two-letter code.
 * Engine keywords are solid, support keywords outlined. It animates in once and centres the view
 * when it becomes the selected keyword.
 */
import { memo, useEffect, useRef } from "react";
import { sameData } from "@/components/graph/sameData";
import type { CSSProperties } from "react";
import { Handle, Position, useReactFlow, type NodeProps } from "@xyflow/react";
import { motion, useReducedMotion } from "motion/react";
import type { KeywordNodeType } from "./types";
import styles from "./keywordmap.module.css";
import { AiKeywordTag } from "@/components/ui/AiKeyword";

/**
 * Invisible handles at the centre of the pill. React Flow only draws an edge between handles, so the pair lines
 * need them. Placed at the centre, the straight line runs centre to centre.
 */
const centreHandle: CSSProperties = {
  left: "50%",
  top: "50%",
  opacity: 0,
  pointerEvents: "none",
  transform: "translate(-50%, -50%)",
};

function KeywordNodeView({ data }: NodeProps<KeywordNodeType>) {
  const flow = useReactFlow();
  const reduced = useReducedMotion();
  const wasSelected = useRef(data.selected);

  // Centre on the keyword when it becomes selected. Not on the first render: the canvas fits everything then.
  useEffect(() => {
    if (data.selected && !wasSelected.current) {
      flow.setCenter(data.cx, data.cy, { zoom: flow.getZoom(), duration: reduced ? 0 : 500 });
    }
    wasSelected.current = data.selected;
  }, [data.selected, data.cx, data.cy, flow, reduced]);

  const style = {
    width: data.width,
    "--kw-color": data.color,
    "--kw-scale": data.scale,
  } as CSSProperties;
  const cls = [styles.node, data.engine ? styles.engine : styles.support, data.selected ? styles.selected : ""].join(" ");

  return (
    <motion.div
      className={cls}
      style={style}
      initial={reduced ? false : { opacity: 0, scale: 0.75 }}
      animate={{ opacity: 1, scale: 1 }}
      transition={{ duration: 0.45, delay: reduced ? 0 : data.order * 0.02, ease: [0.22, 1, 0.36, 1] }}
    >
      <span className={styles.label} aria-hidden="true">
        {data.name}
      </span>
      {data.ai ? <AiKeywordTag /> : null}
      <span className={styles.meta} aria-hidden="true">
        <span className={styles.code}>{data.abbr}</span>
        <span className={styles.count}>{data.count}</span>
      </span>
      <Handle type="target" position={Position.Right} isConnectable={false} style={centreHandle} />
      <Handle type="source" position={Position.Right} isConnectable={false} style={centreHandle} />
    </motion.div>
  );
}

export const KeywordNode = memo(KeywordNodeView, sameData);
