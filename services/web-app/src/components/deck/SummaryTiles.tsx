"use client";
import Link from "next/link";
import type { DeckDetail } from "@/api/client";
import { AiKeywordTag, ManaPips, aiThemeNames } from "@/components/ui";
import {
  aimLine,
  averageSynergy,
  curveBarHeight,
  curveLabel,
  curveTitle,
  engineCardCount,
  powerDrivers,
} from "./model";
import { useCountUp } from "./useCountUp";
import s from "./deck.module.css";

const COLOURS = ["W", "U", "B", "R", "G", "C"];

/** The row of summary tiles: cards, curve, colour pips, synergy, bracket and power. */
export function SummaryTiles({
  deck,
  onOpenBracket,
}: {
  deck: DeckDetail;
  onOpenBracket: () => void;
}) {
  const { stats, bracket, power, cards } = deck.analysis;
  const pips: Record<string, number> = stats.pips;
  const aim = aimLine(bracket);
  const curveMax = Math.max(0, ...stats.curve.map((p) => p.count));
  const pipColours = COLOURS.filter((c) => pips[c] > 0);
  const band = power.band;
  const shownBracket = Math.round(useCountUp(bracket.estimate, { from: 1 }));
  const shownPower = useCountUp(power.score);

  return (
    <section className={s.tiles} aria-label="Deck summary">
      <div className={s.tile} data-testid="tile-cards">
        <div className={s.tileTop}>
          <span>Cards</span>
        </div>
        <div className={s.tileValue}>
          {stats.total_cards}
          <span className={s.tileOf}> / 100</span>
        </div>
        <div className={s.tileSub}>
          {stats.lands} lands · {stats.nonlands} spells
        </div>
      </div>

      <div className={s.tile} data-testid="tile-curve">
        <div className={s.tileTop}>
          <span>Mana curve</span>
          <span>avg {stats.avg_mana_value}</span>
        </div>
        <div className={s.curve}>
          {stats.curve.map((point) => (
            <div key={point.mv} className={s.curveCol}>
              <div
                className={s.curveBar}
                title={curveTitle(point.mv, point.count)}
                style={{ height: curveBarHeight(point.count, curveMax) }}
              />
              <span className={s.curveLabel}>{curveLabel(point.mv)}</span>
            </div>
          ))}
        </div>
      </div>

      <div className={s.tile} data-testid="tile-pips">
        <div className={s.tileTop}>
          <span>Colour pips</span>
        </div>
        <div className={s.pipsWrap}>
          <ManaPips colors={pipColours} counts={pips} />
        </div>
      </div>

      <Link
        href={`/decks/${deck.id}/synergy`}
        className={`${s.tile} ${s.tileInteractive}`}
        data-testid="tile-synergy"
      >
        <div className={s.tileTop}>
          <span>Deck synergy</span>
        </div>
        <div className={s.tileValue}>
          {averageSynergy(cards)}
          <span className={s.tileOf}>/ 100 avg</span>
        </div>
        <div className={s.synBar} aria-hidden="true">
          <span style={{ width: `${Math.max(0, Math.min(100, averageSynergy(cards)))}%` }} />
        </div>
        <div className={s.tileSub}>
          {engineCardCount(cards)} of {stats.nonlands} spells feed the engine
        </div>
      </Link>

      <button
        type="button"
        className={`${s.tile} ${s.tileInteractive} ${s.verdict} ${aim.over ? s.tileWarn : ""}`}
        onClick={onOpenBracket}
        aria-label={`Bracket ${bracket.estimate}, ${bracket.estimate_name}, estimated. ${aim.text}. Open bracket check`}
        data-testid="tile-bracket"
      >
        <div className={s.tileTop}>
          <span>Bracket</span>
          <span>estimated</span>
        </div>
        <div className={s.tileValue}>
          B{shownBracket}
          <span className={s.tileOf}>{bracket.estimate_name}</span>
        </div>
        <span className={aim.over ? s.aimWarn : s.aimText}>{aim.text}</span>
      </button>

      <button
        type="button"
        className={`${s.tile} ${s.tileInteractive} ${s.verdict}`}
        onClick={onOpenBracket}
        aria-label={`Power level ${power.score.toFixed(1)} out of 10. Open bracket check`}
        data-testid="tile-power"
      >
        <div className={s.tileTop}>
          <span>Power level</span>
          <span>
            band {band.min}–{band.max}
          </span>
        </div>
        <div className={s.tileValue}>
          {shownPower.toFixed(1)}
          <span className={s.tileOf}>/ 10</span>
        </div>
        <div className={s.powerBar} aria-hidden="true">
          <span
            className={`${s.powerBand} ${s.sweepBar}`}
            style={{
              left: `${band.min * 10}%`,
              width: `${(band.max - band.min) * 10}%`,
            }}
          />
          <span
            className={`${s.powerMark} ${s.sweepMark}`}
            style={{ left: `calc(${power.score * 10}% - 2px)` }}
          />
        </div>
        <span className={s.tileSub}>Most from {powerDrivers(power)}</span>
      </button>
    </section>
  );
}

/** The deck's themes as shares of 100%: the biggest four on one line, the rest on demand. */
export function DeckThemes({
  themes,
  keywords,
}: {
  themes: DeckDetail["analysis"]["deck_themes"];
  keywords: DeckDetail["analysis"]["keywords"];
}) {
  if (!themes?.length) return null;
  const ai = aiThemeNames(themes, keywords);
  const rest = themes.slice(4);
  return (
    <details className={s.themes} data-testid="deck-themes">
      <summary>
        <span className={s.themesLabel}>Themes</span>
        {themes.slice(0, 4).map((t) => (
          <span key={t.name}>
            {t.name}
            {ai.has(t.name) ? <AiKeywordTag /> : null} <strong>{t.percent}%</strong>
          </span>
        ))}
        {rest.length > 0 && <span className={s.themesMore}>{rest.length} more</span>}
      </summary>
      <table className={s.themesTable}>
        <thead>
          <tr>
            <th scope="col">Theme</th>
            <th scope="col">Share</th>
            <th scope="col">Cards</th>
          </tr>
        </thead>
        <tbody>
          {themes.map((t) => (
            <tr key={t.name}>
              <td>
                {t.name}
                {ai.has(t.name) ? <AiKeywordTag /> : null}
              </td>
              <td>{t.percent}%</td>
              <td>{t.card_count}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </details>
  );
}
