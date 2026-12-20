/** Data carried by the custom React Flow nodes and edges of the keyword map. */
import type { Edge, Node } from "@xyflow/react";
import type { RippleData } from "@/components/graph/Ripple";

export type KeywordNodeData = {
  name: string;
  abbr: string;
  color: string;
  engine: boolean;
  /** True for a keyword the AI proposed: shows the AI tag. */
  ai: boolean;
  count: number;
  width: number;
  scale: number;
  /** Centre of the pill in graph coordinates (where the view centres on selection). */
  cx: number;
  cy: number;
  /** Rank by card count, so bigger keywords animate in first. */
  order: number;
  /** This keyword is the selected one. */
  selected: boolean;
  [key: string]: unknown;
};

export type PairEdgeData = {
  pairIndex: number;
  weight: number;
  label: string;
  strokeWidth: number;
  /** Colour of the selected keyword, for edges that touch it. */
  color: string;
  /** The edge touches the selected keyword. */
  touches: boolean;
  /** This pair's panel is open. */
  pairOpen: boolean;
  /** Set while the line touches the selected keyword: the wave and pulse drawn over it. */
  ripple?: RippleData;
  onOpen: (pairIndex: number) => void;
  [key: string]: unknown;
};

export type KeywordNodeType = Node<KeywordNodeData, "keyword">;
export type PairEdgeType = Edge<PairEdgeData, "pair">;
