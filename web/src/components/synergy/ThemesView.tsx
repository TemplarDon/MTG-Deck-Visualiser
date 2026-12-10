"use client";
/** Themes: one hub per theme, cards clustered beside their hub, bridge cards between hubs. */
import { useMemo } from "react";
import type { AnalysedCard } from "@/api/client";
import { CardRow, KeywordPill, MirrorList, onActivateKey } from "./parts";
import { keywordOf, type SynergyModel, type Theme } from "./model";
import { THEMES_SIZE } from "./layout";
import { layoutThemes } from "./themeLayout";
import styles from "./synergy.module.css";

type Props = {
  model: SynergyModel;
  /** The selected keyword id. Themes uses it as the hub; a keyword that is not a hub falls back to the first theme. */
  kw: string;
  /** The selected card id (already resolved). */
  card: string;
  onHub: (id: string) => void;
  onCard: (id: string) => void;
  onFocus: () => void;
};

const CARD_RADIUS = 8;

export function ThemesView({ model, kw, card, onHub, onCard, onFocus }: Props) {
  const themes = model.analysis.themes.themes;
  const hubIds = useMemo(() => themes.map((t) => t.keyword), [themes]);

  // Theme membership of each card, in theme order: core cards have one theme, bridge cards have several.
  const memberships = useMemo(() => {
    const out = new Map<string, string[]>();
    for (const t of themes) {
      for (const id of [...t.core_ids, ...t.bridge_ids]) {
        const list = out.get(id) ?? [];
        if (!list.includes(t.keyword)) list.push(t.keyword);
        out.set(id, list);
      }
    }
    return out;
  }, [themes]);

  const layout = useMemo(
    () =>
      layoutThemes(
        hubIds,
        [...memberships].map(([id, hubs]) => ({ id, hubs })),
      ),
    [hubIds, memberships],
  );

  const hubId = hubIds.includes(kw) ? kw : (hubIds[0] ?? "");
  const theme = themes.find((t) => t.keyword === hubId);
  const selected = model.cardById.get(card);
  const selectedHubs = selected ? (memberships.get(selected.oracle_id) ?? []) : [];

  const core = theme ? cardsOf(model, theme.core_ids) : [];
  const bridges = theme ? cardsOf(model, theme.bridge_ids) : [];

  return (
    <div className={styles.split}>
      <div className={styles.mainCol}>
        <div role="group" aria-label="Themes" className={styles.themeChips}>
          {themes.map((t) => {
            const def = keywordOf(model, t.keyword);
            const on = t.keyword === hubId;
            return (
              <button
                key={t.keyword}
                type="button"
                aria-pressed={on}
                onClick={() => onHub(t.keyword)}
                className={`${styles.themeChip} ${on ? styles.themeChipOn : ""}`}
                style={{ borderColor: on ? def.color : undefined }}
              >
                <span className={styles.badgeDot} style={{ background: def.color }} aria-hidden="true">
                  {def.abbr}
                </span>
                {def.name}
                <span className={styles.themeChipCount}>{t.card_count}</span>
              </button>
            );
          })}
        </div>
        <div className={styles.canvasWrap}>
          <svg
            role="group"
            aria-label="Theme map"
            width={THEMES_SIZE.width}
            height={THEMES_SIZE.height}
            viewBox={`0 0 ${THEMES_SIZE.width} ${THEMES_SIZE.height}`}
          >
            {[...memberships].flatMap(([id, hubs]) => {
              const p = layout.cards.get(id);
              if (!p) return [];
              return hubs.map((h) => {
                const hp = layout.hubs.get(h);
                if (!hp) return null;
                const on = h === hubId || id === card;
                return (
                  <line
                    key={`${id}-${h}`}
                    x1={p.x}
                    y1={p.y}
                    x2={hp.x}
                    y2={hp.y}
                    style={{
                      stroke: keywordOf(model, h).color,
                      strokeWidth: id === card ? 2 : 1,
                      opacity: on ? 0.75 : 0.07,
                    }}
                  />
                );
              });
            })}
            {themes.map((t: Theme) => {
              const p = layout.hubs.get(t.keyword);
              if (!p) return null;
              const def = keywordOf(model, t.keyword);
              const on = t.keyword === hubId || (selected ? selectedHubs.includes(t.keyword) : false);
              const label = `${def.name} · ${t.card_count}`;
              return (
                <g
                  key={t.keyword}
                  role="button"
                  tabIndex={0}
                  aria-label={label}
                  aria-pressed={t.keyword === hubId}
                  className={styles.svgButton}
                  onClick={() => onHub(t.keyword)}
                  onKeyDown={onActivateKey(() => onHub(t.keyword))}
                >
                  <rect
                    x={p.x - 74}
                    y={p.y - 22}
                    width={148}
                    height={44}
                    rx={22}
                    style={{ fill: on ? def.color : "var(--surface)", stroke: def.color, strokeWidth: 2 }}
                  />
                  <text
                    x={p.x}
                    y={p.y}
                    textAnchor="middle"
                    dominantBaseline="central"
                    style={{ fill: on ? "var(--bg)" : def.color, fontSize: 14, fontWeight: 700 }}
                  >
                    {label}
                  </text>
                </g>
              );
            })}
            {[...memberships].map(([id, hubs]) => {
              const p = layout.cards.get(id);
              const c = model.cardById.get(id);
              if (!p || !c) return null;
              const lit = hubs.includes(hubId);
              const isSelected = id === card;
              const second = hubs[1];
              return (
                <g
                  key={id}
                  role="button"
                  tabIndex={0}
                  aria-label={c.name}
                  aria-pressed={isSelected}
                  className={styles.svgButton}
                  onClick={() => onCard(id)}
                  onKeyDown={onActivateKey(() => onCard(id))}
                >
                  {isSelected ? (
                    <circle cx={p.x} cy={p.y} r={CARD_RADIUS + 5} fill="none" style={{ stroke: "var(--text-strong)", strokeWidth: 2 }} />
                  ) : null}
                  {second ? (
                    <circle cx={p.x} cy={p.y} r={CARD_RADIUS + 3} fill="none" style={{ stroke: keywordOf(model, second).color, strokeWidth: 2 }} />
                  ) : null}
                  <circle
                    cx={p.x}
                    cy={p.y}
                    r={CARD_RADIUS}
                    style={{ fill: keywordOf(model, hubs[0]).color, opacity: lit || isSelected ? 1 : 0.22 }}
                  />
                </g>
              );
            })}
            {selected && selectedHubs.length > 0 && layout.cards.get(selected.oracle_id) ? (
              <text
                x={layout.cards.get(selected.oracle_id)!.x + 14}
                y={layout.cards.get(selected.oracle_id)!.y + 4}
                style={{ fill: "var(--text-strong)", fontSize: 12, paintOrder: "stroke", stroke: "var(--bg)", strokeWidth: 3, pointerEvents: "none" }}
              >
                {selected.name}
              </text>
            ) : null}
          </svg>
        </div>
        <MirrorList
          label="Cards and their themes:"
          items={[...memberships].map(([id, hubs]) => `${model.cardById.get(id)?.name ?? id}: ${hubs.map((h) => keywordOf(model, h).name).join(", ")}`)}
        />
        <div className={styles.caption}>
          <span>
            Cards cluster beside their theme; cards with two or more themes sit between those hubs and carry a ring in their second
            theme&apos;s colour. {model.analysis.themes.outside_count} spells carry no engine theme.
          </span>
        </div>
      </div>

      <aside className={styles.panel} aria-label="Theme details">
        {theme ? (
          <>
            <div>
              <span className={styles.panelLabel}>Theme</span>
              <h2 className={styles.panelTitle}>{keywordOf(model, theme.keyword).name}</h2>
              <KeywordPill keyword={keywordOf(model, theme.keyword)} />
              <p className={styles.def} style={{ marginTop: 10 }}>{keywordOf(model, theme.keyword).definition}</p>
            </div>
            <div className={styles.statGrid}>
              <Stat label="Cards" value={theme.card_count} />
              <Stat label="Core" value={core.length} />
              <Stat label="Bridges" value={bridges.length} />
              <Stat label="Strength" value={theme.strength} />
            </div>
            <p className={styles.muted} style={{ fontSize: 12, margin: 0 }}>
              Strength is calculated by rules, not AI.
            </p>
            <div className={styles.scroll} style={{ maxHeight: 470 }}>
              <p className={styles.sectionLabel} style={{ paddingTop: 10 }}>Bridges · also in other themes</p>
              {bridges.map((c) => (
                <CardRow
                  key={c.oracle_id}
                  card={c}
                  pressed={c.oracle_id === card}
                  others={(memberships.get(c.oracle_id) ?? []).filter((h) => h !== theme.keyword).map((h) => keywordOf(model, h))}
                  onSelect={() => onCard(c.oracle_id)}
                />
              ))}
              <p className={styles.sectionLabel} style={{ paddingTop: 12 }}>Core · this theme only</p>
              {core.map((c) => (
                <CardRow key={c.oracle_id} card={c} pressed={c.oracle_id === card} onSelect={() => onCard(c.oracle_id)} />
              ))}
            </div>
            {theme.gaps.map((g) => (
              <p key={g.keyword} className={styles.gap}>
                Needs more {keywordOf(model, g.keyword).name}: {g.have} of {g.need}
              </p>
            ))}
            {selected ? (
              <button type="button" className={styles.primaryAction} onClick={onFocus}>
                Focus {selected.name} →
              </button>
            ) : null}
          </>
        ) : (
          <p className={styles.def}>This deck has no engine themes.</p>
        )}
      </aside>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className={styles.stat}>
      <div className={styles.statLabel}>{label}</div>
      <div className={styles.statValue}>{value}</div>
    </div>
  );
}

/** Cards for ids, skipping any id the analysis doesn't have. Best score first. */
function cardsOf(model: SynergyModel, ids: string[]): AnalysedCard[] {
  return ids
    .map((id) => model.cardById.get(id))
    .filter((c): c is AnalysedCard => Boolean(c))
    .sort((a, b) => b.score - a.score || a.name.localeCompare(b.name));
}
