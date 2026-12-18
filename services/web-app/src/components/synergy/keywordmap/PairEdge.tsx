"use client";
/**
 * A card-pair line between two keywords. Its width follows the pair's weight. The weight label appears
 * on hover, when the line is selected, or when it touches the selected keyword. Choosing the line or its
 * label opens the pair panel.
 */
import { useState } from "react";
import { BaseEdge, EdgeLabelRenderer, getStraightPath, type EdgeProps } from "@xyflow/react";
import type { PairEdgeType } from "./types";
import styles from "./keywordmap.module.css";
import { RippleOverlay } from "@/components/graph/Ripple";

export function PairEdge({ id, sourceX, sourceY, targetX, targetY, data, selected }: EdgeProps<PairEdgeType>) {
  const [hover, setHover] = useState(false);
  if (!data) return null;
  const [path, labelX, labelY] = getStraightPath({ sourceX, sourceY, targetX, targetY });
  const open = () => data.onOpen(data.pairIndex);
  const showLabel = hover || selected || data.touches || data.pairOpen;
  const stroke = data.pairOpen ? "var(--text-strong)" : data.touches ? data.color : "var(--border-strong)";

  return (
    <>
      <g
        className={styles.edgeHit}
        onClick={open}
        onMouseEnter={() => setHover(true)}
        onMouseLeave={() => setHover(false)}
      >
        <BaseEdge id={id} path={path} interactionWidth={18} style={{ stroke, strokeWidth: data.strokeWidth }} />
        {data.ripple ? <RippleOverlay path={path} width={data.strokeWidth} data={data.ripple} /> : null}
      </g>
      {showLabel ? (
        <EdgeLabelRenderer>
          <button
            type="button"
            className={`${styles.edgeLabel} ${data.pairOpen ? styles.edgeLabelOn : ""}`}
            style={{ transform: `translate(-50%, -50%) translate(${labelX}px, ${labelY}px)` }}
            aria-label={`${data.label}: ${data.weight} card pairs`}
            onClick={open}
          >
            {data.weight}
          </button>
        </EdgeLabelRenderer>
      ) : null}
    </>
  );
}
