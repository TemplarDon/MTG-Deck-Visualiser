"use client";
/**
 * The centre card's insight, inside the Focus side panel: what it does (AI note), its rules text, its keyword tags
 * with role and source, combos and bracket notes. Read-only, the same data as the Card insight page.
 */
import Link from "next/link";
import { api } from "@/api/client";
import type { KeywordDef } from "@/api/client";
import { useAsync } from "@/components/ui";
import { InsightTags } from "@/components/insight/InsightTags";
import type { SynergyModel } from "../model";
import styles from "../synergy.module.css";
import s from "./focus.module.css";
import { CardText } from "@/components/ui/CardText";

export function FocusInsight({ deckId, oracleId, model }: { deckId: number; oracleId: string; model: SynergyModel }) {
  const { data, error } = useAsync(() => api.getCardInsight(deckId, oracleId), `insight-${deckId}-${oracleId}`);
  const keywords = new Map<string, KeywordDef>(model.keywordById);

  if (error) return <p className={s.insightMuted}>Couldn&apos;t load this card&apos;s insight.</p>;
  if (!data) return <div className="skel" style={{ height: 160 }} aria-label="Loading card insight" />;

  const { card, ai } = data;
  return (
    <div className={s.insight}>
      <section aria-labelledby="focus-what">
        <p id="focus-what" className={styles.sectionLabel}>
          What it does
        </p>
        {ai?.note ? (
          <p className={s.insightNote}>
            <CardText text={ai.note} />
          </p>
        ) : (
          <p className={s.insightMuted}>No AI note yet.</p>
        )}
        {card.oracle_text ? (
          <details className={s.insightOracle}>
            <summary>Rules text</summary>
            <p>{card.oracle_text}</p>
          </details>
        ) : null}
      </section>

      <section aria-labelledby="focus-tags">
        <p id="focus-tags" className={styles.sectionLabel}>
          Keyword tags
        </p>
        <InsightTags tags={data.tags} removed={data.removed_by_ai ?? []} keywords={keywords} />
      </section>

      {data.combos.length > 0 ? (
        <section aria-labelledby="focus-combos">
          <p id="focus-combos" className={styles.sectionLabel}>
            Combos
          </p>
          <ul className={s.insightList}>
            {data.combos.map((c) => (
              <li key={c.id}>
                <CardText text={c.oracle_ids.map((id) => model.cardById.get(id)?.name ?? "Card outside this deck").join(" + ")} />
                {c.produces.length > 0 ? <span className={s.insightMuted}> · {c.produces.join(", ")}</span> : null}
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {data.bracket_notes.length > 0 ? (
        <section aria-labelledby="focus-bracket">
          <p id="focus-bracket" className={styles.sectionLabel}>
            Bracket
          </p>
          {data.bracket_notes.map((n) => (
            <p key={n} className={s.insightNote}>
              <CardText text={n} />
            </p>
          ))}
        </section>
      ) : null}

      <Link className={s.insightLink} href={`/decks/${deckId}/cards/${encodeURIComponent(oracleId)}`}>
        Full card insight →
      </Link>
    </div>
  );
}
