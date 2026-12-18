"use client";

import Link from "next/link";
import { useState } from "react";
import type { CardInsight, KeywordDef } from "@/api/client";
import { Button, KeywordBadge } from "@/components/ui";
import s from "./insight.module.css";

type Partner = CardInsight["partners"][number];

const FIRST_COUNT = 12;

/** Linked cards, strongest pair first (the API's order). The first 12 show; the rest sit behind "Show all". */
export function InsightPartners({
  deckId,
  partners,
  keywords,
}: {
  deckId: number;
  partners: Partner[];
  keywords: Map<string, KeywordDef>;
}) {
  const [showAll, setShowAll] = useState(false);
  const shown: Partner[] = showAll ? partners : partners.slice(0, FIRST_COUNT);

  return (
    <>
      <ul className={s.partners}>
        {shown.map((p) => (
          <li key={p.oracle_id}>
            <Link className={s.partner} href={`/decks/${deckId}/cards/${encodeURIComponent(p.oracle_id)}`}>
              <span className={s.partnerName} data-card={p.oracle_id}>{p.name}</span>
              {p.strength != null ? (
                <span className={s.strength} title={p.combo ? "Commander Spellbook combo" : `Pair strength ${p.strength}`}>
                  <span className={s.strengthBar} aria-hidden="true">
                    <span className={s.strengthFill} style={{ width: `${p.strength}%` }} />
                  </span>
                  <span className={s.strengthNum}>{p.combo ? "Combo" : `Strength ${p.strength}`}</span>
                </span>
              ) : null}
              <span className={s.partnerScore}>Synergy {p.score}</span>
              <span className={s.partnerKeywords}>
                {p.keywords.map((id) => {
                  const kw = keywords.get(id);
                  return kw ? <KeywordBadge key={id} keyword={kw} showName={false} /> : null;
                })}
              </span>
            </Link>
          </li>
        ))}
      </ul>
      {partners.length > FIRST_COUNT ? (
        <Button className={s.showAll} onClick={() => setShowAll((v) => !v)}>
          {showAll ? "Show fewer" : `Show all ${partners.length}`}
        </Button>
      ) : null}
    </>
  );
}
