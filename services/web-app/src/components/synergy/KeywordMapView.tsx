"use client";
/**
 * Keyword map: keywords as pills linked by card-pair counts, drawn on the React Flow canvas, with a side panel
 * for the selected keyword or pair. Full keyword names are shown everywhere.
 */
import { AiKeywordTag, KeywordInfo, isAiKeyword } from "@/components/ui";
import { useState } from "react";
import type { AnalysedCard } from "@/api/client";
import { MirrorList, CardRow, KeywordPill } from "./parts";
import {
  cardsForKeyword,
  keywordOf,
  otherEngineKeywords,
  pairsFor,
  type SynergyModel,
} from "./model";
import { KeywordMapCanvas } from "./keywordmap/KeywordMapCanvas";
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
  // Choosing empty canvas clears the highlight. The side panel keeps its keyword, which the URL and chips need.
  const [cleared, setCleared] = useState(false);
  const pair = pairIndex === null ? undefined : model.pairs[pairIndex];

  function selectKeyword(id: string) {
    setPairIndex(null);
    setCleared(false);
    onKeyword(id);
  }

  return (
    <div className={styles.split}>
      <div className={styles.mainCol}>
        <KeywordMapCanvas
          model={model}
          focus={cleared ? null : kw}
          pairIndex={pairIndex}
          onKeyword={selectKeyword}
          onPair={setPairIndex}
          onClear={() => setCleared(true)}
        />
        <MirrorList
          label="Keywords in a rule, with card counts:"
          items={model.mapKeywords.map((k) => `${keywordOf(model, k.keyword).name}, ${k.count} cards`)}
        />
        <div className={styles.caption}>
          <span>
            Pill size: cards with the keyword. Line width and the number on it: linked card pairs. Select a line or its
            number to compare both sides.
          </span>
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
                  {def.name}{isAiKeyword(def) ? <AiKeywordTag /> : null} · {k.count}
                </button>
              );
            })}
          </p>
        ) : null}
      </div>

      <aside className={styles.panel} aria-label="Keyword details">
        {pair ? (
          <PairPanel model={model} pairIndex={pairIndex!} onBack={() => selectKeyword(pair.a)} />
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
        <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
          <KeywordPill keyword={def} />
          <KeywordInfo keyword={def} />
        </span>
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
  const names = (ids: string[]) => ids.map((id) => model.cardById.get(id)).filter((c): c is AnalysedCard => Boolean(c));
  const left = names(pair.a_ids);
  const right = names(pair.b_ids);
  return (
    <>
      <div
        role="group"
        aria-label={`${a.name} × ${b.name}`}
        style={{ display: "flex", flexWrap: "wrap", alignItems: "center", gap: 8 }}
      >
        <KeywordPill keyword={a} />
        <span className="muted">×</span>
        <KeywordPill keyword={b} />
      </div>
      <p className={styles.def}>
        {pair.weight} card pairs. Every card on the left works with every card on the right.
      </p>
      <div className={styles.pairGrid}>
        <PairList title={`${a.name} · ${left.length}`} cards={left} />
        <PairList title={`${b.name} · ${right.length}`} cards={right} />
      </div>
      <button type="button" className={styles.secondary} onClick={onBack}>
        Back to {a.name}
      </button>
    </>
  );
}

function PairList({ title, cards }: { title: string; cards: AnalysedCard[] }) {
  return (
    <div>
      <p className={styles.sectionLabel}>{title}</p>
      <div className={styles.pairCards}>
        {cards.map((c, i) => (
          <span key={`${c.oracle_id}-${i}`} className={styles.pairCard} data-card={c.oracle_id}>
            {c.name}
          </span>
        ))}
      </div>
    </div>
  );
}
