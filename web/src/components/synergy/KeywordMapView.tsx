"use client";
/** Keyword map: keyword circles linked by card-pair counts, with a side panel for the selected keyword or pair. */
import { useMemo, useState } from "react";
import type { AnalysedCard } from "@/api/client";
import { MirrorList, CardRow, KeywordPill, onActivateKey } from "./parts";
import {
  cardsForKeyword,
  keywordOf,
  otherEngineKeywords,
  pairsFor,
  type SynergyModel,
} from "./model";
import { MAP_CENTRE, MAP_RADIUS, MAP_SIZE, mapNodeRadius, pairStrokeWidth, ringPositions } from "./layout";
import styles from "./synergy.module.css";

type Props = {
  model: SynergyModel;
  /** The selected keyword id (already resolved). */
  kw: string;
  /** The selected card id (already resolved). */
  card: string;
  onKeyword: (id: string) => void;
  onCard: (id: string) => void;
};

export function KeywordMapView({ model, kw, card, onKeyword, onCard }: Props) {
  // The selected pair is kept here, not in the URL. Leaving the view clears it, as in the mockup.
  const [pairIndex, setPairIndex] = useState<number | null>(null);
  const positions = useMemo(
    () => ringPositions(model.mapKeywords.map((k) => k.keyword), MAP_CENTRE, MAP_RADIUS),
    [model],
  );
  const pair = pairIndex === null ? undefined : model.pairs[pairIndex];

  function selectKeyword(id: string) {
    setPairIndex(null);
    onKeyword(id);
  }

  return (
    <div className={styles.split}>
      <div className={styles.mainCol}>
        <div className={styles.canvasWrap}>
          <svg
            role="group"
            aria-label="Keyword map"
            width={MAP_SIZE.width}
            height={MAP_SIZE.height}
            viewBox={`0 0 ${MAP_SIZE.width} ${MAP_SIZE.height}`}
          >
            {model.pairs.map((p, i) => {
              const a = positions.get(p.a);
              const b = positions.get(p.b);
              if (!a || !b) return null;
              const selected = pairIndex === i;
              const involved = !selected && (p.a === kw || p.b === kw);
              const stroke = selected ? "var(--text-strong)" : involved ? keywordOf(model, kw).color : "var(--border-strong)";
              return (
                <line
                  key={`line-${i}`}
                  x1={a.x}
                  y1={a.y}
                  x2={b.x}
                  y2={b.y}
                  style={{ stroke, strokeWidth: pairStrokeWidth(p.weight, model.maxWeight), opacity: selected || involved ? 0.8 : 0.45 }}
                />
              );
            })}
            {model.pairs.map((p, i) => {
              const a = positions.get(p.a);
              const b = positions.get(p.b);
              if (!a || !b) return null;
              const mx = (a.x + b.x) / 2;
              const my = (a.y + b.y) / 2;
              const selected = pairIndex === i;
              const label = `${keywordOf(model, p.a).name} and ${keywordOf(model, p.b).name}: ${p.weight} card pairs`;
              return (
                <g
                  key={`label-${i}`}
                  role="button"
                  tabIndex={0}
                  aria-label={label}
                  aria-pressed={selected}
                  className={styles.svgButton}
                  onClick={() => setPairIndex(i)}
                  onKeyDown={onActivateKey(() => setPairIndex(i))}
                >
                  <rect
                    x={mx - 22}
                    y={my - 14}
                    width={44}
                    height={28}
                    rx={14}
                    style={{ fill: "var(--bg)", stroke: selected ? "var(--text-strong)" : "var(--border-strong)" }}
                  />
                  <text
                    x={mx}
                    y={my}
                    textAnchor="middle"
                    dominantBaseline="central"
                    className="mono"
                    style={{ fill: selected ? "var(--text)" : "var(--text-muted)", fontSize: 12, fontWeight: 600 }}
                  >
                    {p.weight}
                  </text>
                </g>
              );
            })}
            {model.mapKeywords.map((k) => {
              const p = positions.get(k.keyword);
              if (!p) return null;
              const def = keywordOf(model, k.keyword);
              const r = mapNodeRadius(k.count);
              const selected = k.keyword === kw;
              return (
                <g
                  key={k.keyword}
                  role="button"
                  tabIndex={0}
                  aria-label={`${def.name}, ${k.count} cards`}
                  aria-pressed={selected}
                  className={styles.svgButton}
                  onClick={() => selectKeyword(k.keyword)}
                  onKeyDown={onActivateKey(() => selectKeyword(k.keyword))}
                >
                  {selected ? (
                    <circle cx={p.x} cy={p.y} r={r + 6} fill="none" style={{ stroke: def.color, strokeWidth: 2 }} />
                  ) : null}
                  <circle cx={p.x} cy={p.y} r={r} style={{ fill: def.color }} />
                  <text
                    x={p.x}
                    y={p.y}
                    textAnchor="middle"
                    dominantBaseline="central"
                    className="mono"
                    style={{ fill: "var(--bg)", fontSize: 14, fontWeight: 600 }}
                  >
                    {def.abbr}
                  </text>
                  <text
                    x={p.x}
                    y={p.y + r + 18}
                    textAnchor="middle"
                    style={{ fill: selected ? "var(--text-strong)" : "var(--text-soft)", fontSize: 13, fontWeight: 600 }}
                  >
                    {def.name} · {k.count}
                  </text>
                </g>
              );
            })}
          </svg>
        </div>
        <MirrorList
          label="Keywords in a rule, with card counts:"
          items={model.mapKeywords.map((k) => `${keywordOf(model, k.keyword).name}, ${k.count} cards`)}
        />
        <div className={styles.caption}>
          <span>Circle size: cards with the keyword. Line weight and number: linked card pairs. Select a number to compare both sides.</span>
        </div>
        {model.looseKeywords.length > 0 ? (
          <p className={styles.loose}>
            <span>Not in a rule yet:</span>
            {model.looseKeywords.map((k) => {
              const def = keywordOf(model, k.keyword);
              const on = !pair && k.keyword === kw;
              return (
                <button
                  key={k.keyword}
                  type="button"
                  className={`${styles.looseButton} ${on ? styles.looseButtonOn : ""}`}
                  aria-pressed={on}
                  onClick={() => selectKeyword(k.keyword)}
                >
                  {def.name} · {k.count}
                </button>
              );
            })}
          </p>
        ) : null}
      </div>

      <aside className={styles.panel} aria-label="Keyword details">
        {pair ? (
          <PairPanel
            model={model}
            pairIndex={pairIndex!}
            onBack={() => selectKeyword(pair.a)}
          />
        ) : (
          <KeywordPanel model={model} kw={kw} card={card} onPair={setPairIndex} onCard={onCard} />
        )}
      </aside>
    </div>
  );
}

function KeywordPanel({
  model,
  kw,
  card,
  onPair,
  onCard,
}: {
  model: SynergyModel;
  kw: string;
  card: string;
  onPair: (index: number) => void;
  onCard: (id: string) => void;
}) {
  const def = keywordOf(model, kw);
  const related = pairsFor(model, kw);
  const cards = cardsForKeyword(model, kw);
  const maxWeight = model.maxWeight;
  return (
    <>
      <div>
        <KeywordPill keyword={def} />
        {def.definition ? <p className={styles.def} style={{ marginTop: 10 }}>{def.definition}</p> : null}
      </div>
      {related.length > 0 ? (
        <div>
          <p className={styles.sectionLabel}>Connects to</p>
          <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
            {related.map(({ index, pair, partner }) => {
              const partnerDef = keywordOf(model, partner);
              return (
                <button key={index} type="button" className={styles.linkButton} onClick={() => onPair(index)}>
                  <span style={{ width: 10, height: 10, borderRadius: "50%", background: partnerDef.color, flex: "none" }} />
                  <span style={{ flex: 1, textAlign: "left" }}>{partnerDef.name}</span>
                  <span className={styles.weightBar}>
                    <span className={styles.weightFill} style={{ background: partnerDef.color, width: `${Math.round((100 * pair.weight) / maxWeight)}%` }} />
                  </span>
                  <span className={styles.weightNum}>{pair.weight}</span>
                </button>
              );
            })}
          </div>
        </div>
      ) : null}
      <div>
        <p className={styles.sectionLabel} style={{ display: "flex", justifyContent: "space-between" }}>
          <span>{cards.length} cards · select one to focus it</span>
          <span>other themes</span>
        </p>
        <div className={styles.scroll}>
          {cards.map((c: AnalysedCard) => (
            <CardRow
              key={c.oracle_id}
              card={c}
              pressed={c.oracle_id === card}
              others={otherEngineKeywords(model, c, kw)}
              onSelect={() => onCard(c.oracle_id)}
            />
          ))}
        </div>
      </div>
    </>
  );
}

function PairPanel({ model, pairIndex, onBack }: { model: SynergyModel; pairIndex: number; onBack: () => void }) {
  const pair = model.pairs[pairIndex];
  const a = keywordOf(model, pair.a);
  const b = keywordOf(model, pair.b);
  const names = (ids: string[]) => ids.map((id) => model.cardById.get(id)?.name).filter((n): n is string => Boolean(n));
  const left = names(pair.a_ids);
  const right = names(pair.b_ids);
  return (
    <>
      <div style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}>
        <KeywordPill keyword={a} />
        <span className="muted">×</span>
        <KeywordPill keyword={b} />
      </div>
      <p className={styles.def}>
        {pair.weight} card pairs. Every card on the left works with every card on the right.
      </p>
      <div className={styles.pairGrid}>
        <PairList title={`${a.name} · ${left.length}`} names={left} />
        <PairList title={`${b.name} · ${right.length}`} names={right} />
      </div>
      <button type="button" className={styles.secondary} onClick={onBack}>
        Back to {a.name}
      </button>
    </>
  );
}

function PairList({ title, names }: { title: string; names: string[] }) {
  return (
    <div>
      <p className={styles.sectionLabel}>{title}</p>
      <div className={styles.pairCards}>
        {names.map((n, i) => (
          <span key={`${n}-${i}`} className={styles.pairCard}>
            {n}
          </span>
        ))}
      </div>
    </div>
  );
}
