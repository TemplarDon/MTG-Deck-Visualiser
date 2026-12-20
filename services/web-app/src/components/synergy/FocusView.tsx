"use client";
/**
 * Focus: one card in the centre, with the cards it links to round it, grouped by the keyword that links them.
 * The graph stays mounted when the centre changes, so cards that stay move and new ones fade in.
 */
import { AiKeywordTag, KeywordInfo, isAiKeyword } from "@/components/ui";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/api/client";
import type { AnalysedCard, FocusGraph } from "@/api/client";
import { ErrorState, useAsync } from "@/components/ui";
import { GraphCanvas } from "@/components/graph/GraphCanvas";
import { reducedMotion } from "@/components/graph/motion";
import { MirrorList } from "./parts";
import { keywordOf, rankOf, type SynergyModel } from "./model";
import { buildFocusFlow, focusRing } from "./focus/focusGraph";
import { focusNodeTypes } from "./focus/FocusNodes";
import { useLeavingNodes } from "./focus/useLeavingNodes";
import { FocusInsight } from "./focus/FocusInsight";
import { LinkBreakdown } from "./LinkBreakdown";
import { pairLinks } from "./pairLinks";
import { FLOW_ARROW } from "./focus/focusGraph";
import { strengthStroke, strengthWord } from "./strength";
import styles from "./synergy.module.css";

type Props = {
  deckId: number;
  model: SynergyModel;
  /** The centre card id (already resolved). */
  card: string;
  onCard: (id: string) => void;
  onKeyword: (id: string) => void;
};

export function FocusView({ deckId, model, card, onCard, onKeyword }: Props) {
  // The search text is kept above the graph, so it survives a change of centre card.
  const [search, setSearch] = useState("");
  const centre = model.cardById.get(card);
  if (!centre) {
    return <p className={styles.empty}>That card isn&apos;t in this deck.</p>;
  }
  return (
    <FocusGraphView
      deckId={deckId}
      model={model}
      centre={centre}
      search={search}
      onSearch={setSearch}
      onCard={onCard}
      onKeyword={onKeyword}
    />
  );
}

type GraphProps = {
  deckId: number;
  model: SynergyModel;
  centre: AnalysedCard;
  search: string;
  onSearch: (text: string) => void;
  onCard: (id: string) => void;
  onKeyword: (id: string) => void;
};

/** Loads the focus graph for the centre card and draws it. The keyword filter is dropped when the new centre has no such group. */
function FocusGraphView({ deckId, model, centre, search, onSearch, onCard, onKeyword }: GraphProps) {
  const zeroLinks = centre.links === 0;
  // A card with no links has nothing to fetch: the rules-only answer is the same as the API's.
  const { data, error, loading, reload } = useAsync<FocusGraph | null>(
    () => (zeroLinks ? Promise.resolve(null) : api.getFocus(deckId, centre.oracle_id)),
    `focus-${deckId}-${centre.oracle_id}`,
  );
  const [group, setGroup] = useState<string | null>(null);
  const [compare, setCompare] = useState<string | null>(null);

  // While the links load, the ring is empty: the old cards fade out and the new ones fade in.
  const ring = useMemo(() => (!loading && data ? focusRing(data, model) : []), [loading, data, model]);
  const activeGroup = group && ring.some((g) => g.keyword === group) ? group : null;
  const shown = useMemo(
    () => (activeGroup ? ring.filter((g) => g.keyword === activeGroup) : ring),
    [ring, activeGroup],
  );
  // Partners with a pair strength, strongest first (the API gives no per-part breakdown, so none is shown).
  const partners = useMemo(() => {
    const seen = new Map<string, { id: string; name: string; strength: number; combo: boolean }>();
    for (const g of ring)
      for (const n of g.nodes)
        if (n.strength != null && !seen.has(n.id)) seen.set(n.id, { id: n.id, name: n.name, strength: n.strength, combo: !!n.combo });
    return [...seen.values()].sort((a, b) => b.strength - a.strength || a.name.localeCompare(b.name));
  }, [ring]);
  const picked = partners.find((p) => p.id === compare) ?? null;
  const rank = data ? data.rank : rankOf(model, centre);

  function pickGroup(keyword: string) {
    if (activeGroup === keyword) {
      setGroup(null);
      return;
    }
    setGroup(keyword);
    onKeyword(keyword);
  }

  // A clicked card: the camera eases over to it first, then it becomes the centre.
  const [flight, setFlight] = useState<{ from: string; to: string } | null>(null);
  const flying = flight && flight.from === centre.oracle_id ? flight : null;
  useEffect(() => {
    if (!flying) return;
    const t = window.setTimeout(() => onCard(flying.to), 450);
    return () => window.clearTimeout(t);
    // onCard is remade every render; the flight is what starts the timer.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [flying]);
  function flyTo(id: string) {
    if (reducedMotion()) return onCard(id);
    setFlight({ from: centre.oracle_id, to: id });
  }
  const target = flying ? flying.to : picked?.id;

  const flow = buildFocusFlow({
    model,
    centre,
    groups: shown,
    selectedKeyword: activeGroup,
    loading,
    rank,
    onCard: flyTo,
    onPick: pickGroup,
  });
  const nodes = useLeavingNodes(flow.nodes);

  if (error) {
    return <ErrorState error={error} onRetry={reload} title="Couldn't load this card's links" />;
  }

  const needle = search.trim().toLowerCase();
  const matches = needle ? model.synergy.filter((c) => c.name.toLowerCase().includes(needle)) : model.synergy;
  const noLinks = !loading && ring.length === 0;
  const fitKey = `${centre.oracle_id}|${loading ? "wait" : "ready"}|${activeGroup ?? ""}`;

  return (
    <div className={styles.split}>
      <aside className={styles.focusLayout}>
        <div className={styles.focusCard}>
          <div className={styles.panelLabel}>{centre.group}</div>
          <h2 className={styles.panelTitle} data-card={centre.oracle_id}>
            {centre.name}
          </h2>
          <div className={styles.focusStats}>
            <Stat label="Synergy" value={String(centre.score)} accent />
            <Stat label="Links" value={String(centre.links)} />
            <Stat label="Rank" value={String(rank)} suffix={` / ${model.synergy.length}`} />
          </div>
          {!loading && ring.length > 0 ? (
            <>
              <p className={styles.sectionLabel}>Linked through</p>
              <div className={styles.pillList}>
                {ring.map((g) => {
                  const def = keywordOf(model, g.keyword);
                  const on = activeGroup === g.keyword;
                  return (
                    <div key={g.keyword} style={{ display: "flex", alignItems: "center", gap: 2 }}>
                      <button
                        type="button"
                        aria-pressed={on}
                        className={`${styles.pill} ${on ? styles.pillOn : ""}`}
                        style={{ flex: 1 }}
                        onClick={() => pickGroup(g.keyword)}
                      >
                        <KeywordAbbr abbr={def.abbr} colour={def.color} />
                        <span style={{ flex: 1, textAlign: "left" }}>
                          {def.name}
                          {isAiKeyword(def) ? <AiKeywordTag /> : null}
                          {g.partnerKeywords.length > 0 ? (
                            <span className={styles.pillRelation}>
                              {FLOW_ARROW[g.flow]} {g.partnerKeywords.join(", ")}
                            </span>
                          ) : null}
                        </span>
                        <span className={styles.pillCount}>{g.nodes.length}</span>
                      </button>
                      <KeywordInfo keyword={def} />
                    </div>
                  );
                })}
              </div>
            </>
          ) : null}
        </div>

        {partners.length > 0 ? (
          <div className={styles.focusCard} aria-label="Pair strength">
            <div className={styles.sectionLabel}>Pair strength · strongest partners first</div>
            {picked ? (
              <div className={styles.strengthPick}>
                <span className={styles.strengthBig}>{picked.combo ? "100" : picked.strength}</span>
                <span>
                  {strengthWord(picked)}, with <span data-card={picked.id}>{picked.name}</span>
                </span>
              </div>
            ) : null}
            {picked && data ? (
              <LinkBreakdown
                links={pairLinks(data.edges, centre.oracle_id, picked.id)}
                combo={picked.combo}
                keywords={model.keywordById}
                self={centre.name}
                partner={picked.name}
              />
            ) : null}
            <div className={styles.pillList}>
              {partners.slice(0, 12).map((p) => {
                const st = strengthStroke(p.strength);
                return (
                  <button
                    key={p.id}
                    type="button"
                    aria-pressed={compare === p.id}
                    data-card={p.id}
                    className={`${styles.pill} ${compare === p.id ? styles.pillOn : ""}`}
                    onClick={() => setCompare(compare === p.id ? null : p.id)}
                  >
                    <span style={{ flex: 1, textAlign: "left", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                      {p.name}
                    </span>
                    <span className={styles.weightBar} aria-hidden="true">
                      <span className={styles.weightFill} style={{ width: `${p.strength}%`, opacity: st.opacity, background: "var(--accent)" }} />
                    </span>
                    <span className={styles.pillCount}>{p.combo ? "Combo" : p.strength}</span>
                  </button>
                );
              })}
            </div>
            {picked ? (
              <button type="button" className={styles.secondary} style={{ marginTop: 8 }} onClick={() => onCard(picked.id)}>
                Focus on <span data-card={picked.id}>{picked.name}</span>
              </button>
            ) : null}
          </div>
        ) : null}

        <div className={styles.focusCard}>
          <FocusInsight deckId={deckId} oracleId={centre.oracle_id} model={model} />
        </div>

        <div className={styles.focusCard} style={{ padding: 10 }}>
          <label className={styles.search}>
            <span className="visually-hidden">Find a card</span>
            <input
              type="search"
              placeholder="Find a card in this deck"
              value={search}
              onChange={(e) => onSearch(e.target.value)}
            />
          </label>
          <div className={styles.searchList}>
            {matches.map((c) => (
              <button
                key={c.oracle_id}
                type="button"
                aria-pressed={c.oracle_id === centre.oracle_id}
                data-card={c.oracle_id}
                className={`${styles.searchRow} ${c.oracle_id === centre.oracle_id ? styles.searchRowOn : ""}`}
                onClick={() => onCard(c.oracle_id)}
              >
                <span className={styles.searchRowName}>{c.name}</span>
                <span className={styles.pillCount}>{c.score}</span>
              </button>
            ))}
          </div>
        </div>
      </aside>

      {noLinks ? (
        <div className={styles.focusCanvas}>
          <div className={styles.empty}>
            <strong>No synergy links</strong>
            None of this card&apos;s keywords appear in the rules. It may still earn its slot as a staple.
          </div>
        </div>
      ) : (
        <div className={styles.focusCanvas} aria-busy={loading}>
          <GraphCanvas
            ariaLabel={`Cards linked to ${centre.name}`}
            nodes={nodes}
            edges={flow.edges}
            nodeTypes={focusNodeTypes}
            height={820}
            fitKey={fitKey}
            focusId={target ? `card:${target}` : undefined}
            minimap={false}
          />
          {!loading ? (
            <MirrorList
              label={`Cards linked to ${centre.name}:`}
              items={ring.flatMap((g) => g.nodes.map((n) => `${n.name}, through ${g.name}, synergy ${n.score}`))}
            />
          ) : null}
        </div>
      )}
    </div>
  );
}

function KeywordAbbr({ abbr, colour }: { abbr: string; colour: string }) {
  return (
    <span className={styles.badgeDot} style={{ background: colour }} aria-hidden="true">
      {abbr}
    </span>
  );
}

function Stat({ label, value, suffix, accent }: { label: string; value: string; suffix?: string; accent?: boolean }) {
  return (
    <div>
      <div className={styles.focusStatLabel}>{label}</div>
      <div className={`${styles.focusStatValue} ${accent ? styles.focusScore : ""}`}>
        {value}
        {suffix ? <span className={styles.focusStatLabel}>{suffix}</span> : null}
      </div>
    </div>
  );
}
