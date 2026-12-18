"use client";
import type { ReactNode } from "react";
import type { DeckDetail } from "@/api/client";
import { colourNames } from "@/components/ui";
import { useRouter } from "next/navigation";
import { DeleteDeckButton } from "@/components/ui/DeleteDeckButton";
import s from "./deck.module.css";

const SITE_NAMES: Record<string, string> = { archidekt: "Archidekt" };

/** Kicker line (colours, source), the deck name, and on the right the card controls and Delete deck. */
export function DeckHeader({ deck, controls }: { deck: DeckDetail; controls?: ReactNode }) {
  const router = useRouter();
  const site = SITE_NAMES[deck.source_site] ?? deck.source_site.charAt(0).toUpperCase() + deck.source_site.slice(1);
  const colours = colourNames(deck.analysis.stats.color_identity);
  return (
    <header className={s.header}>
      <div className={s.kicker}>
        Commander · {colours} · Imported from{" "}
        {deck.source_url ? (
          <a href={deck.source_url} target="_blank" rel="noreferrer">
            {site} link
            <span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        ) : (
          `${site} link`
        )}
      </div>
      <div className={s.titleRow}>
        <h1 className={s.title}>{deck.name}</h1>
        <div className={s.headTools}>
          <DeleteDeckButton deckId={deck.id} deckName={deck.name} onDeleted={() => router.push("/")} />
          {controls}
        </div>
      </div>
    </header>
  );
}
