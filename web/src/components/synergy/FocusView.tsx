"use client";
/** Focus: one card in the centre, with the cards it links to on a ring, grouped by the keyword that links them. */
import { useState } from "react";
import { api } from "@/api/client";
import type { FocusGraph } from "@/api/client";
import Link from "next/link";
import { ErrorState, useAsync } from "@/components/ui";
import insight from "@/components/deck/ai.module.css";
import { MirrorList, onActivateKey } from "./parts";
import { keywordOf, rankOf, type SynergyModel } from "./model";
import { FOCUS_CENTRE, FOCUS_SIZE, focusRing, type RingGroup } from "./layout";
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
      key={centre.oracle_id}
      deckId={deckId}
      model={model}
      centreId={centre.oracle_id}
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
  centreId: string;
  search: string;
  onSearch: (text: string) => void;
  onCard: (id: string) => void;
  onKeyword: (id: string) => void;
};

/** Loads the focus graph for one centre card. Keyed by the card, so the group filter resets when the centre changes. */
function FocusGraphView({ deckId, model, centreId, search, onSearch, onCard, onKeyword }: GraphProps) {
  const centre = model.cardById.get(centreId)!;
  const zeroLinks = centre.links === 0;
  // A card with no links has nothing to fetch: the rules-only answer is the same as the API's.
  const { data, error, loading, reload } = useAsync<FocusGraph | null>(
    () => (zeroLinks ? Promise.resolve(null) : api.getFocus(deckId, centre.oracle_id)),
    `focus-${deckId}-${centre.oracle_id}`,
  );
  const [group, setGroup] = useState<string | null>(null);

  if (loading) {
    return (
      <div className={styles.split} aria-busy="true">
        <div className={`skel ${styles.skeleton}`} />
        <div className={`skel ${styles.skeleton}`} />
      </div>
    );
  }
  if (error) {
    return <ErrorState error={error} onRetry={reload} title="Couldn't load this card's links" />;
  }

  const ring = data ? focusRing(data) : [];
  const rank = data ? data.rank : rankOf(model, centre);
  const shown = group ? ring.filter((g) => g.keyword === group) : ring;

  function pickGroup(keyword: string) {
    if (group === keyword) {
      setGroup(null);
      return;
    }
    setGroup(keyword);
    onKeyword(keyword);
  }

  const needle = search.trim().toLowerCase();
  const matches = needle ? model.synergy.filter((c) => c.name.toLowerCase().includes(needle)) : model.synergy;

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
          <Link className={insight.insightLink} href={`/decks/${deckId}/cards/${encodeURIComponent(centre.oracle_id)}`}>
            Card insight →
          </Link>
          {ring.length > 0 ? (
            <>
              <p className={styles.sectionLabel}>Linked through</p>
              <div className={styles.pillList}>
                {ring.map((g) => {
                  const def = keywordOf(model, g.keyword);
                  const on = group === g.keyword;
                  return (
                    <button
                      key={g.keyword}
                      type="button"
                      aria-pressed={on}
                      className={`${styles.pill} ${on ? styles.pillOn : ""}`}
                      onClick={() => pickGroup(g.keyword)}
                    >
                      <KeywordAbbr abbr={def.abbr} colour={def.color} />
                      <span style={{ flex: 1, textAlign: "left" }}>{def.name}</span>
                      <span className={styles.pillCount}>{g.nodes.length}</span>
                    </button>
                  );
                })}
              </div>
            </>
          ) : null}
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
                aria-pressed={c.oracle_id === centreId}
                className={`${styles.searchRow} ${c.oracle_id === centreId ? styles.searchRowOn : ""}`}
                onClick={() => onCard(c.oracle_id)}
              >
                <span className={styles.searchRowName}>{c.name}</span>
                <span className={styles.pillCount}>{c.score}</span>
              </button>
            ))}
          </div>
        </div>
      </aside>

      {ring.length === 0 ? (
        <div className={styles.focusCanvas}>
          <div className={styles.empty}>
            <strong>No synergy links</strong>
            None of this card&apos;s keywords appear in the rules. It may still earn its slot as a staple.
          </div>
        </div>
      ) : (
        <div className={styles.focusCanvas}>
          <div className={styles.canvasWrap}>
            <FocusSvg model={model} centre={centre} groups={shown} selected={group} onPick={pickGroup} onCard={onCard} />
          </div>
          <MirrorList
            label={`Cards linked to ${centre.name}:`}
            items={ring.flatMap((g) => g.nodes.map((n) => `${n.name}, through ${keywordOf(model, g.keyword).name}, synergy ${n.score}`))}
          />
        </div>
      )}
    </div>
  );
}

function FocusSvg({
  model,
  centre,
  groups,
  selected,
  onPick,
  onCard,
}: {
  model: SynergyModel;
  centre: { name: string; score: number };
  groups: RingGroup[];
  selected: string | null;
  onPick: (keyword: string) => void;
  onCard: (id: string) => void;
}) {
  const cx = FOCUS_CENTRE.x;
  const cy = FOCUS_CENTRE.y;
  return (
    <svg
      role="group"
      aria-label={`Cards linked to ${centre.name}`}
      width={FOCUS_SIZE.width}
      height={FOCUS_SIZE.height}
      viewBox={`0 0 ${FOCUS_SIZE.width} ${FOCUS_SIZE.height}`}
    >
      {groups.map((g) => {
        const def = keywordOf(model, g.keyword);
        return (
          <g key={`spoke-${g.keyword}`}>
            <line
              x1={cx}
              y1={cy}
              x2={g.hub.x}
              y2={g.hub.y}
              style={{ stroke: def.color, strokeWidth: 3 + g.nodes.length / 3, opacity: 0.75 }}
            />
            {g.nodes.map((n) => (
              <line
                key={`${g.keyword}-${n.id}`}
                x1={g.hub.x}
                y1={g.hub.y}
                x2={n.point.x}
                y2={n.point.y}
                style={{ stroke: def.color, strokeWidth: 1, opacity: 0.45 }}
              />
            ))}
          </g>
        );
      })}
      {groups.map((g) => {
        const def = keywordOf(model, g.keyword);
        const text = `${def.abbr}  ${def.name} · ${g.nodes.length}`;
        const width = text.length * 7.5 + 28;
        const on = selected === g.keyword;
        return (
          <g
            key={`pill-${g.keyword}`}
            role="button"
            tabIndex={0}
            aria-pressed={on}
            aria-label={`${def.name}, ${g.nodes.length} cards`}
            className={styles.svgButton}
            onClick={() => onPick(g.keyword)}
            onKeyDown={onActivateKey(() => onPick(g.keyword))}
          >
            <rect
              x={g.hub.x - width / 2}
              y={g.hub.y - 16}
              width={width}
              height={32}
              rx={16}
              style={{ fill: on ? def.color : "var(--bg)", stroke: def.color, strokeWidth: 2 }}
            />
            <text
              x={g.hub.x}
              y={g.hub.y}
              textAnchor="middle"
              dominantBaseline="central"
              style={{ fill: on ? "var(--bg)" : def.color, fontSize: 12, fontWeight: 700, fontFamily: "var(--font-display)" }}
            >
              {text}
            </text>
          </g>
        );
      })}
      {groups.flatMap((g) => {
        const def = keywordOf(model, g.keyword);
        return g.nodes.map((n) => {
          const right = Math.cos(n.angle) >= 0;
          return (
            <g
              key={`node-${n.id}`}
              role="button"
              tabIndex={0}
              aria-label={`${n.name}, synergy ${n.score}`}
              className={styles.svgButton}
              onClick={() => onCard(n.id)}
              onKeyDown={onActivateKey(() => onCard(n.id))}
            >
              <circle cx={n.point.x} cy={n.point.y} r={7} style={{ fill: def.color }} />
              <text
                x={n.point.x + (right ? 12 : -12)}
                y={n.point.y + 4}
                textAnchor={right ? "start" : "end"}
                style={{ fill: "var(--text-soft)", fontSize: 11.5 }}
              >
                {n.name}
              </text>
            </g>
          );
        });
      })}
      <g role="img" aria-label={`Centre card: ${centre.name}, synergy ${centre.score}`}>
        <circle cx={cx} cy={cy} r={36} style={{ fill: "var(--accent)" }} />
        <text
          x={cx}
          y={cy}
          textAnchor="middle"
          dominantBaseline="central"
          className="mono"
          style={{ fill: "var(--accent-ink)", fontSize: 20, fontWeight: 600 }}
        >
          {centre.score}
        </text>
        <text
          x={cx}
          y={cy + 56}
          textAnchor="middle"
          style={{ fill: "var(--text-strong)", fontSize: 14, fontWeight: 700, fontFamily: "var(--font-display)" }}
        >
          {centre.name}
        </text>
      </g>
    </svg>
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
