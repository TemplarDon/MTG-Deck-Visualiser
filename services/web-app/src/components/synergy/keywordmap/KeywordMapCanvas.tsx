"use client";
/**
 * The keyword map drawn on the shared React Flow canvas. Keywords are pills, card pairs are lines.
 * Choosing empty canvas clears the highlight (the side panel keeps its keyword).
 */
import { useEffect, useMemo, useState } from "react";
import { GraphCanvas } from "@/components/graph/GraphCanvas";
import type { SynergyModel } from "../model";
import { buildKeywordGraph } from "./buildGraph";
import { KeywordNode } from "./KeywordNode";
import { PairEdge } from "./PairEdge";

// Defined once, outside the component, so React Flow does not rebuild the node and edge types each render.
const nodeTypes = { keyword: KeywordNode };
const edgeTypes = { pair: PairEdge };

type Props = {
  model: SynergyModel;
  /** The highlighted keyword, or null for none. */
  focus: string | null;
  /** The pair whose panel is open, if any. */
  pairIndex: number | null;
  onKeyword: (id: string) => void;
  onPair: (pairIndex: number) => void;
  onClear: () => void;
};

/** True under 640 px wide. Read after mount, so the server render uses the desktop height. */
function useNarrow(): boolean {
  const [narrow, setNarrow] = useState(false);
  useEffect(() => {
    const query = window.matchMedia("(max-width: 639px)");
    const sync = () => setNarrow(query.matches);
    sync();
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  return narrow;
}

export function KeywordMapCanvas({ model, focus, pairIndex, onKeyword, onPair, onClear }: Props) {
  const narrow = useNarrow();
  const graph = useMemo(
    () => buildKeywordGraph(model, focus, pairIndex, onPair),
    [model, focus, pairIndex, onPair],
  );
  return (
    <GraphCanvas
      nodes={graph.nodes}
      edges={graph.edges}
      nodeTypes={nodeTypes}
      edgeTypes={edgeTypes}
      ariaLabel="Keyword map"
      height={narrow ? 460 : 640}
      minimap={!narrow}
      onNodeClick={(_, node) => onKeyword(node.id)}
      onPaneClick={onClear}
    />
  );
}
