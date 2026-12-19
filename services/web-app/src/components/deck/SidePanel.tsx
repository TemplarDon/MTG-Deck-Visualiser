"use client";
import { useState } from "react";
import type { AnalysedCard, DeckDetail } from "@/api/client";
import { BadgeLegend } from "./BadgeLegend";
import { BracketPanel } from "./BracketPanel";
import { CardPanel } from "./CardPanel";
import { useDeckNotes } from "@/components/ai/useDeckNotes";
import { PowerPanel } from "./PowerPanel";
import s from "./deck.module.css";

export type PanelName = "bracket" | "card";

/** Right-hand panel: Bracket check (with power and badge key) or the selected card. */
export function SidePanel({
  deck,
  byId,
  selected,
  panel,
  onPanel,
  onSelect,
  saving,
  error,
  onTarget,
}: {
  deck: DeckDetail;
  byId: Map<string, AnalysedCard>;
  selected: AnalysedCard | undefined;
  panel: PanelName;
  onPanel: (panel: PanelName) => void;
  onSelect: (oracleId: string) => void;
  saving: boolean;
  error: string | null;
  onTarget: (target: number | null) => void;
}) {
  // The opening animations play once: switching back to the bracket check shows the final values.
  const notes = useDeckNotes(deck.id, deck.version_id);
  const [intro, setIntro] = useState(true);
  if (intro && panel !== "bracket") setIntro(false);
  const cardLabel = selected ? `Card · ${selected.name.split(",")[0]}` : "Card";
  return (
    <aside id="side-panel" className={s.side} aria-label="Side panel">
      <div role="group" aria-label="Side panel views" className={s.segGroup}>
        <button
          type="button"
          className={`${s.seg} ${panel === "bracket" ? s.segOn : ""}`}
          aria-pressed={panel === "bracket"}
          onClick={() => onPanel("bracket")}
        >
          Bracket check
        </button>
        <button
          type="button"
          className={`${s.seg} ${panel === "card" ? s.segOn : ""}`}
          aria-pressed={panel === "card"}
          onClick={() => onPanel("card")}
        >
          {cardLabel}
        </button>
      </div>

      {panel === "bracket" ? (
        <>
          <BracketPanel
            deck={deck}
            byId={byId}
            saving={saving}
            error={error}
            onTarget={onTarget}
            onSelect={onSelect}
            intro={intro}
          />
          <PowerPanel power={deck.analysis.power} estimate={deck.analysis.bracket.estimate} byId={byId} intro={intro} />
          <BadgeLegend />
        </>
      ) : (
        <CardPanel
          deckId={deck.id}
          card={selected}
          analysis={deck.analysis}
          byId={byId}
          onSelect={onSelect}
          notes={notes}
        />
      )}
    </aside>
  );
}
