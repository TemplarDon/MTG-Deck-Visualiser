"use client";
/**
 * Themes: one hub per theme, cards around their hubs (bridge cards between hubs), drawn with React Flow.
 * The selected theme is the keyword in the URL; a card in the URL is selected too.
 */
import { AiKeywordTag, KeywordInfo, isAiKeyword } from "@/components/ui";
import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { AnalysedCard } from "@/api/client";
import { CardRow, KeywordPill, MirrorList } from "./parts";
import { keywordOf, type SynergyModel } from "./model";
import { ThemesCanvas } from "./themes/ThemesCanvas";
import { buildThemeFlow, cardNodeId, layoutThemes, themeMemberships } from "./themes/themeGraph";
import styles from "./synergy.module.css";

/** How much room the "N more themes" chip needs at the end of the row. */
const MORE_ROOM = 150;
const CHIP_GAP = 8;

type Props = {
  model: SynergyModel;
  /** The selected keyword id. Themes uses it as the hub; a keyword that is not a hub falls back to the first theme. */
  kw: string;
  /** The selected card id (already resolved). */
  card: string;
  /** The URL names the card, so it starts out picked. */
  picked: boolean;
  onHub: (id: string) => void;
  onCard: (id: string) => void;
  onFocus: () => void;
};

export function ThemesView({ model, kw, card, picked, onHub: pickHub, onCard: pickCard, onFocus }: Props) {
  // A picked card shows its own links; choosing a theme or empty canvas goes back to the theme.
  const [spotlight, setSpotlight] = useState(picked);
  const [onHub, onCard] = useMemo(
    () => [
      (id: string) => { setSpotlight(false); pickHub(id); },
      (id: string) => { setSpotlight(true); pickCard(id); },
    ],
    [pickHub, pickCard],
  );
  const themes = model.analysis.themes.themes;
  const hubIds = useMemo(() => themes.map((t) => t.keyword), [themes]);

  // Theme membership of each card, in theme order: core cards have one theme, bridge cards have several.
  const memberships = useMemo(() => themeMemberships(themes), [themes]);

  // Positions depend only on the deck, so they stay put when the selection changes.
  const points = useMemo(() => layoutThemes(model, themes, memberships), [model, themes, memberships]);

  const hubId = hubIds.includes(kw) ? kw : (hubIds[0] ?? "");
  const theme = themes.find((t) => t.keyword === hubId);
  const selected = model.cardById.get(card);

  const flow = useMemo(
    () =>
      buildThemeFlow({
        model,
        themes,
        memberships,
        points,
        hubKeyword: hubId,
        card,
        spotlight,
        onHub,
        onCard,
      }),
    [model, themes, memberships, points, hubId, card, spotlight, onHub, onCard],
  );

  // One row of theme chips, biggest first, as many as fit; the rest behind "N more themes" (canvas v6 Synergy board).
  // A hidden copy of every chip is measured to find how many fit. The picked theme always shows.
  const [allChips, setAllChips] = useState(false);
  const [fit, setFit] = useState(themes.length);
  const rowRef = useRef<HTMLDivElement>(null);
  const measureRef = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const row = rowRef.current;
    const measure = measureRef.current;
    if (!row || !measure) return;
    const count = () => {
      const widths = [...measure.children].map((c) => (c as HTMLElement).offsetWidth);
      const room = row.clientWidth;
      const total = widths.reduce((a, w) => a + w + CHIP_GAP, 0) - CHIP_GAP;
      if (total <= room) return setFit(widths.length);
      let used = 0;
      let n = 0;
      for (const w of widths) {
        if (used + w + CHIP_GAP + MORE_ROOM > room) break;
        used += w + CHIP_GAP;
        n += 1;
      }
      setFit(Math.max(1, n));
    };
    count();
    const ro = new ResizeObserver(count);
    ro.observe(row);
    return () => ro.disconnect();
  }, [themes, model]);
  const hubIndex = themes.findIndex((t) => t.keyword === hubId);
  const chips = allChips
    ? themes
    : hubIndex >= fit
      ? [...themes.slice(0, Math.max(0, fit - 1)), themes[hubIndex]]
      : themes.slice(0, fit);
  const hidden = themes.length - chips.length;

  const chipBody = (t: (typeof themes)[number]) => {
    const def = keywordOf(model, t.keyword);
    return (
      <>
        <span className={styles.badgeDot} style={{ background: def.color }} aria-hidden="true">
          {def.abbr}
        </span>
        {def.name}
        {isAiKeyword(def) ? <AiKeywordTag /> : null}
        <span className={styles.themeChipCount}>{t.card_count}</span>
      </>
    );
  };

  const core = theme ? cardsOf(model, theme.core_ids) : [];
  const bridges = theme ? cardsOf(model, theme.bridge_ids) : [];

  return (
    <div className={styles.split}>
      <div className={styles.mainCol}>
        <div className={styles.themeChipsWrap}>
          <div ref={measureRef} className={styles.themeChipsMeasure} aria-hidden="true">
            {themes.map((t) => (
              <span key={t.keyword} className={styles.themeChip}>
                {chipBody(t)}
              </span>
            ))}
          </div>
          <div ref={rowRef} role="group" aria-label="Themes" className={`${styles.themeChips} ${allChips ? "" : styles.themeChipsOneRow}`}>
            {chips.map((t) => {
              const on = t.keyword === hubId;
              return (
                <button
                  key={t.keyword}
                  type="button"
                  aria-pressed={on}
                  onClick={() => onHub(t.keyword)}
                  className={`${styles.themeChip} ${on ? styles.themeChipOn : ""}`}
                  style={{ borderColor: on ? keywordOf(model, t.keyword).color : undefined }}
                >
                  {chipBody(t)}
                </button>
              );
            })}
            {hidden > 0 || allChips ? (
              <button type="button" className={styles.moreChip} aria-expanded={allChips} onClick={() => setAllChips((v) => !v)}>
                {allChips ? "Fewer themes" : `${hidden} more themes`} <span aria-hidden="true">{allChips ? "▴" : "▾"}</span>
              </button>
            ) : null}
          </div>
        </div>
        <ThemesCanvas
          ariaLabel="Theme map"
          nodes={flow.nodes}
          edges={flow.edges}
          links={flow.links}
          focusId={spotlight && memberships.has(card) ? cardNodeId(card) : undefined}
          fitKey={hubId}
          onPaneClick={() => setSpotlight(false)}
        />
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
              <span style={{ display: "inline-flex", alignItems: "center", gap: 4 }}>
                <KeywordPill keyword={keywordOf(model, theme.keyword)} />
                <KeywordInfo keyword={keywordOf(model, theme.keyword)} />
              </span>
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
                Focus <span data-card={selected.oracle_id}>{selected.name}</span> →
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
