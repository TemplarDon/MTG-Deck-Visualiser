"use client";
/**
 * The selection effects of the React Flow graphs: a wave that runs out along a link from the selected node, and a
 * soft pulse under strong links. Partner nodes brighten through `partnerNode`, styled in graph.css.
 */
import { BaseEdge, getBezierPath, type Edge, type EdgeProps, type Node } from "@xyflow/react";
import type { CSSProperties } from "react";

export type RippleData = {
  /** Changes with the selection, so the wave runs again. */
  wave: string;
  /** Which end of the edge the selected node is on. */
  from: "source" | "target";
  delay: number;
  strong: boolean;
  color: string;
  [key: string]: unknown;
};

export function RippleOverlay({ path, width, data }: { path: string; width: number; data: RippleData }) {
  return (
    <>
      {data.strong ? (
        <path className="ripple-pulse" d={path} style={{ stroke: data.color, strokeWidth: width + 6 }} />
      ) : null}
      <path
        key={data.wave}
        className={data.from === "source" ? "ripple-wave" : "ripple-wave is-reverse"}
        d={path}
        pathLength={1}
        style={{ stroke: data.color, strokeWidth: width + 3, animationDelay: `${data.delay}ms` }}
      />
    </>
  );
}

export function RippleEdge(props: EdgeProps<Edge<RippleData>>) {
  const [path] = getBezierPath(props);
  const width = Number(props.style?.strokeWidth ?? 2);
  return (
    <>
      <BaseEdge path={path} style={props.style} markerStart={props.markerStart} markerEnd={props.markerEnd} />
      {props.data ? <RippleOverlay path={path} width={width} data={props.data} /> : null}
    </>
  );
}

export const rippleEdgeTypes = { ripple: RippleEdge };

/** Marks a node as a partner of the selected one: it lights up as the wave reaches it. */
export function partnerNode(node: Node, color: string, delay: number): Node {
  return {
    ...node,
    className: [node.className, "is-partner"].filter(Boolean).join(" "),
    style: { ...node.style, "--glow": color, "--delay": `${delay + 400}ms` } as CSSProperties,
  };
}
