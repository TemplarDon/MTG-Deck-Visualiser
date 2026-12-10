"use client";
/**
 * Focus: one card in the centre, with the cards it links to round it, grouped by the keyword that links them.
 * The graph stays mounted when the centre changes, so cards that stay move and new ones fade in.
 */
import { KeywordInfo } from "@/components/ui";
import { useMemo, useState } from "react";
import { api } from "@/api/client";
import type { AnalysedCard, FocusGraph } from "@/api/client";
import { ErrorState, useAsync } from "@/components/ui";
import { GraphCanvas } from "@/components/graph/GraphCanvas";
import { MirrorList } from "./parts";
import { keywordOf, rankOf, type SynergyModel } from "./model";
import { buildFocusFlow, focusRing } from "./focus/focusGraph";
import { focusNodeTypes } from "./focus/FocusNodes";
import { useLeavingNodes } from "./focus/useLeavingNodes";
import { FocusInsight } from "./focus/FocusInsight";
import { FLOW_ARROW } from "./focus/focusGraph";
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

  // While the links load, the ring is empty: the old cards fade out and the new ones fade in.
  const ring = useMemo(() => (!loading && data ? focusRing(data, model) : []), [loading, data, model]);
  const activeGroup = group && ring.some((g) => g.keyword === group) ? group : null;
  const shown = useMemo(
    () => (activeGroup ? ring.filter((g) => g.keyword === activeGroup) : ring),
    [ring, activeGroup],
  );
  const rank = data ? data.rank : rankOf(model, centre);

  function pickGroup(keyword: string) {
    if (activeGroup === keyword) {
      setGroup(null);
      return;
    }
    setGroup(keyword);
    onKeyword(keyword);
  }

  const flow = buildFocusFlow({
    model,
    centre,
    groups: shown,
    selectedKeyword: activeGroup,
    loading,
    rank,
    onCard,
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
          <h2 className={styles.panelTitle}>{centre.name}</h2>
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
