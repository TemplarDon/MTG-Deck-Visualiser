import type { DeckDetail } from "@/api/client";
import { colourNames } from "@/components/ui";
import s from "./deck.module.css";

const SITE_NAMES: Record<string, string> = { archidekt: "Archidekt" };

/** Kicker line (commander, colours, source) and the deck name. */
export function DeckHeader({ deck }: { deck: DeckDetail }) {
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
      <h1 className={s.title}>{deck.name}</h1>
    </header>
  );
}
