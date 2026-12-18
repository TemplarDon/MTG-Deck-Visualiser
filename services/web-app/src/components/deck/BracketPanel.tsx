"use client";
import type { AnalysedCard, DeckDetail } from "@/api/client";
import { BRACKET_NAMES } from "@/api/client";
import { StatusWord } from "./StatusWord";
import { ruleStatus } from "./model";
import { useCountUp } from "./useCountUp";
import s from "./deck.module.css";
import { CardText } from "@/components/ui/CardText";

const TARGETS = [1, 2, 3, 4, 5];

/**
 * Bracket check: the estimate, the target picker, one row per bracket rule and the list of unknowns.
 * Picking a target saves it through the page (onTarget).
 */
export function BracketPanel({
  deck,
  byId,
  saving,
  error,
  onTarget,
  onSelect,
  intro,
}: {
  deck: DeckDetail;
  byId: Map<string, AnalysedCard>;
  saving: boolean;
  error: string | null;
  onTarget: (target: number | null) => void;
  onSelect: (oracleId: string) => void;
  /** True until the side panel is first switched: count up as the page opens, not on every return. */
  intro: boolean;
}) {
  const { bracket } = deck.analysis;
  const target = deck.intent.target_bracket ?? null;
  const nameOf = (id: string) => byId.get(id)?.name ?? id;
  const cutIds = new Set(bracket.cards_to_cut);
  const shownEstimate = Math.round(useCountUp(bracket.estimate, { from: 1, animate: intro }));

  return (
    <section id="bracket-check" className={s.section} aria-labelledby="bracket-heading">
      <div className={s.estRow}>
        <div className={s.estBox}>
          <span className={s.estNum}>{shownEstimate}</span>
          <span className={s.estLabel}>BRACKET</span>
        </div>
        <div>
          <h2 id="bracket-heading" className={s.panelTitle}>
            {bracket.estimate_name}
          </h2>
          <p className={s.text}>Estimated from the card list. The highest rule below sets it.</p>
        </div>
      </div>

      <div>
        <div className={s.targetHead}>
          <span id="target-label">Your target</span>
          <span className={s.saving} role="status">
            {saving ? "Saving…" : ""}
          </span>
        </div>
        <div role="group" aria-labelledby="target-label" className={s.targets}>
          {TARGETS.map((n) => (
            <button
              key={n}
              type="button"
              className={`${s.seg} ${s.target} ${target === n ? s.segOn : ""}`}
              aria-pressed={target === n}
              aria-label={`Bracket ${n}, ${BRACKET_NAMES[n]}`}
              onClick={() => onTarget(n)}
            >
              {n}
            </button>
          ))}
          <button
            type="button"
            className={`${s.seg} ${s.target} ${target === null ? s.segOn : ""}`}
            aria-pressed={target === null}
            aria-label="Not sure"
            onClick={() => onTarget(null)}
          >
            ?
          </button>
        </div>
        {error ? (
          <p className={s.errorText} role="alert">
            {error}
          </p>
        ) : null}
      </div>

      <div className={s.rules}>
        {bracket.rules.map((rule) => {
          const status = ruleStatus(rule);
          return (
            <div key={rule.id} className={s.rule}>
              <div className={s.ruleHead}>
                <span className={s.ruleName}>{rule.name}</span>
                <span className={s.ruleValue}>{rule.value}</span>
                <StatusWord tone={status.tone}>{status.word}</StatusWord>
              </div>
              <p className={s.ruleDetail}>
                <CardText text={rule.detail} />
              </p>
              {rule.oracle_ids.length > 0 ? (
                <div className={s.chips}>
                  {rule.oracle_ids.map((id) => (
                    <button key={id} type="button" className={s.nameChip} onClick={() => onSelect(id)}>
                      <span data-card={id}>{nameOf(id)}</span>
                      {cutIds.has(id) ? <span className={s.cutMark}>cut</span> : null}
                    </button>
                  ))}
                </div>
              ) : null}
              {rule.id === "two_card_combos" && bracket.combos.length > 0 ? (
                <ul className={s.combos}>
                  {bracket.combos.map((combo) => (
                    <li key={combo.id} className={s.combo}>
                      {combo.produces.some((p) => /infinite/i.test(p)) ? (
                        <span className={s.infinite}>
                          <span aria-hidden="true">∞ </span>Infinite
                        </span>
                      ) : null}
                      <CardText text={combo.oracle_ids.map(nameOf).join(" + ")} />. Produces: {combo.produces.join(", ") || "none listed"}
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
          );
        })}
      </div>

      {bracket.unknowns.length > 0 ? (
        <div className={s.dashed}>
          <div className={s.dashedTitle}>{"What the list can't show"}</div>
          <ul>
            {bracket.unknowns.map((u) => (
              <li key={u}>{u}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </section>
  );
}
