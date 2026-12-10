"use client";
/**
 * Graph lab (experimental): the deck's synergy as a force graph, in 2D (canvas) or 3D (WebGL), with cards or
 * keywords as nodes. Links that go from an enabler to a payoff show arrows and flowing particles in that direction.
 * Built with react-force-graph so it can be compared with the React Flow views.
 */
import dynamic from "next/dynamic";
import { useEffect, useMemo, useRef, useState } from "react";
import { KeywordInfo } from "@/components/ui";
import { keywordOf, type SynergyModel } from "../model";
import { cardGraph, keywordGraph, type LabNode } from "./labGraph";
import s from "./lab.module.css";

// The libraries touch `window` when they load, so they are only loaded in the browser.
const Lab2D = dynamic(() => import("./Lab2D"), { ssr: false, loading: () => <div className={s.loading}>Loading 2D graph…</div> });
const Lab3D = dynamic(() => import("./Lab3D"), { ssr: false, loading: () => <div className={s.loading}>Loading 3D graph…</div> });

type Mode = "cards" | "keywords";
type Dim = "2d" | "3d";

function Toggle<T extends string>({ label, value, options, onChange }: {
  label: string;
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className={s.group}>
      <span className={s.groupLabel} id={`lab-${label}`}>{label}</span>
      <div role="group" aria-labelledby={`lab-${label}`} className={s.seg}>
        {options.map((o) => (
          <button key={o.id} type="button" aria-pressed={value === o.id} className={value === o.id ? s.segOn : s.segBtn}
            onClick={() => onChange(o.id)}>
            {o.label}
          </button>
        ))}
      </div>
    </div>
  );
}

export function LabView({ model, kw, card, onCard, onKeyword }: {
  model: SynergyModel;
  kw: string;
  card: string;
  onCard: (id: string) => void;
  onKeyword: (id: string) => void;
}) {
  const [mode, setMode] = useState<Mode>("keywords");
  const [dim, setDim] = useState<Dim>("3d");
  const [direction, setDirection] = useState(true);
  const [onlyKw, setOnlyKw] = useState(false);
  // While true, everything not linked to the selected node is faded. Clicking empty space turns it off.
  const [pinned, setPinned] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 900, height: 720 });

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(([e]) => setSize({ width: Math.floor(e.contentRect.width), height: window.innerWidth < 640 ? 480 : 720 }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const graph = useMemo(
    () => (mode === "cards" ? cardGraph(model, onlyKw ? kw : undefined) : keywordGraph(model)),
    [mode, model, onlyKw, kw],
  );
  const directed = graph.links.filter((l) => l.directed).length;
  const kwDef = keywordOf(model, kw);

  const select = (n: LabNode) => {
    setPinned(true);
    if (n.kind === "card") onCard(n.id);
    else onKeyword(n.id);
  };
  const props = { graph, width: size.width, height: size.height, showDirection: direction,
    selectedId: pinned ? (mode === "cards" ? card : kw) : undefined, onSelect: select,
    onBackground: () => setPinned(false) };

  return (
    <div className={s.wrap}>
      <div className={s.bar}>
        <span className={s.badge}>Experimental</span>
        <Toggle label="Show" value={mode} onChange={setMode}
          options={[{ id: "cards", label: "Cards" }, { id: "keywords", label: "Keywords" }]} />
        <Toggle label="View" value={dim} onChange={setDim}
          options={[{ id: "2d", label: "2D" }, { id: "3d", label: "3D" }]} />
        <label className={s.check}>
          <input type="checkbox" checked={direction} onChange={(e) => setDirection(e.target.checked)} />
          Show enabler → payoff direction
        </label>
        {mode === "cards" ? (
          <label className={s.check}>
            <input type="checkbox" checked={onlyKw} onChange={(e) => setOnlyKw(e.target.checked)} />
            Only links through {kwDef.name} <KeywordInfo keyword={kwDef} />
          </label>
        ) : null}
      </div>
      <p className={s.legend}>
        {graph.nodes.length} {mode === "cards" ? "cards" : "keywords"} · {graph.links.length} links, {directed} with a
        direction. Coloured links with particles flow from the <b>enabler</b> to the <b>payoff</b>; grey links are
        synergies with no clear direction. Hover a node to highlight its partners, click it to select it, drag to move,
        scroll to zoom{dim === "3d" ? ", drag empty space to rotate" : ""}. Everything not linked to the selected
        {mode === "cards" ? " card" : " keyword"} is faded; click empty space to see it all.
      </p>
      <div ref={box} className={s.canvas} style={{ height: size.height }} aria-label="Synergy force graph" role="figure">
        {dim === "2d" ? <Lab2D key={`2d-${mode}-${onlyKw}`} {...props} /> : <Lab3D key={`3d-${mode}-${onlyKw}`} {...props} />}
      </div>
    </div>
  );
}
