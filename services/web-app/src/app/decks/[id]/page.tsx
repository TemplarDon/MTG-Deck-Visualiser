"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useEffect, useState } from "react";
import { api, ApiError } from "@/api/client";
import type { DeckDetail } from "@/api/client";
import { ErrorState, useAsync } from "@/components/ui";
import { AIReview } from "@/components/deck/AIReview";
import { AIStatusBar } from "@/components/deck/AIStatusBar";
import { CardControls, CardStacks } from "@/components/deck/CardStacks";
import { useDeckView } from "@/components/deck/useDeckView";
import { DeckHeader } from "@/components/deck/DeckHeader";
import { ChecksSummary, HealthChecks } from "@/components/deck/HealthChecks";
import { cardsById, type GroupMode } from "@/components/deck/model";
import { SidePanel, type PanelName } from "@/components/deck/SidePanel";
import { StaleBanner } from "@/components/deck/StaleBanner";
import { DeckThemes, SummaryTiles } from "@/components/deck/SummaryTiles";
import ai from "@/components/deck/ai.module.css";
import { StarDivider } from "@/components/ui/StarDivider";
import s from "@/components/deck/deck.module.css";
import { registerCards } from "@/components/ui/cardRegistry";
import { useRememberPips } from "@/components/ui/deckTint";

function messageOf(e: unknown): string {
  return e instanceof ApiError ? e.message : "Something went wrong.";
}

/** Deck overview at /decks/[id]: one getDeck call feeds every part of the page. */
export default function DeckPage() {
  const params = useParams();
  const deckId = Number(params.id);
  const { data: deck, error, reload, setData } = useAsync(() => api.getDeck(deckId), `deck-${deckId}`);
  useRememberPips(deckId, deck?.analysis.stats.pips);

  const [selected, setSelected] = useState<string | null>(null);
  const [mode, setMode] = useState<GroupMode>("type");
  const { view, setView, size, setSize } = useDeckView();
  const [panel, setPanel] = useState<PanelName>("bracket");
  const [checksOpen, setChecksOpen] = useState(false);
  const [targetSaving, setTargetSaving] = useState(false);
  const [targetError, setTargetError] = useState<string | null>(null);
  const [reanalysing, setReanalysing] = useState(false);
  const [reanalyseError, setReanalyseError] = useState<string | null>(null);

  // While the AI is reading the deck, re-fetch it every 5 s so new tags and the summary appear by themselves.
  const aiBusy = deck?.ai?.state === "queued" || deck?.ai?.state === "running";
  useEffect(() => {
    if (!aiBusy) return;
    const timer = window.setInterval(() => {
      if (document.visibilityState !== "visible") return;
      api.getDeck(deckId).then(setData, () => {
        // A failed poll is retried on the next tick.
      });
    }, 5000);
    return () => window.clearInterval(timer);
  }, [aiBusy, deckId, setData]);

  if (!deck) {
    if (error instanceof ApiError && error.status === 404) {
      return (
        <div className="page-wide">
          <div className={s.pageError}>
            <p>{"This deck doesn't exist any more."}</p>
            <Link href="/">Back to My decks</Link>
          </div>
        </div>
      );
    }
    if (error) {
      return (
        <div className="page-wide">
          <ErrorState error={error} onRetry={reload} title="Couldn't load this deck" />
        </div>
      );
    }
    return (
      <div className="page-wide" aria-busy="true" aria-label="Loading deck">
        <div className="skel" style={{ height: 80, width: 360, marginBottom: 20 }} />
        <div className={s.tiles}>
          {[0, 1, 2, 3, 4].map((i) => (
            <div key={i} className="skel" style={{ height: 96 }} />
          ))}
        </div>
      </div>
    );
  }

  const current: DeckDetail = deck;
  const { analysis } = current;
  const byId = cardsById(analysis.cards);
  registerCards(analysis.cards);
  const selectedCard = selected ? byId.get(selected) : undefined;

  function openBracket() {
    setPanel("bracket");
    document.getElementById("bracket-check")?.scrollIntoView({ block: "start" });
  }

  function selectCard(oracleId: string) {
    setSelected(oracleId);
    setPanel("card");
    if (window.matchMedia("(max-width: 900px)").matches) {
      document.getElementById("side-panel")?.scrollIntoView({ block: "start" });
    }
  }

  async function saveTarget(target: number | null) {
    setTargetSaving(true);
    setTargetError(null);
    try {
      setData(await api.putIntent(deckId, { ...current.intent, target_bracket: target }));
    } catch (e) {
      setTargetError(messageOf(e));
    } finally {
      setTargetSaving(false);
    }
  }

  async function reanalyse() {
    setReanalysing(true);
    setReanalyseError(null);
    try {
      setData(await api.putIntent(deckId, current.intent));
    } catch (e) {
      setReanalyseError(messageOf(e));
    } finally {
      setReanalysing(false);
    }
  }

  return (
    <div className="page-wide">
      <DeckHeader
        deck={deck}
        onAIStarted={reload}
        controls={
          <CardControls
            mode={mode}
            onMode={setMode}
            view={view}
            size={size}
            onView={setView}
            onSize={setSize}
            categories={analysis.cards.some((c) => c.categories?.length)}
          />
        }
      />
      <AIStatusBar ai={deck.ai} />
      {deck.stale ? <StaleBanner busy={reanalysing} error={reanalyseError} onReanalyse={reanalyse} /> : null}
      <SummaryTiles deck={deck} onOpenBracket={openBracket} />
      <StarDivider className={s.summaryDivider} />
      {/* Themes and the checks summary share one line; checks that need a look, or all of them on Show, go below. */}
      <div className={s.themeCheckRow}>
        <DeckThemes themes={analysis.deck_themes} keywords={analysis.keywords} />
        <ChecksSummary health={analysis.health} open={checksOpen} onToggle={() => setChecksOpen((v) => !v)} />
      </div>
      <HealthChecks health={analysis.health} byId={byId} showPassing={checksOpen} />
      <div className={s.body}>
        <div className={ai.row}>
          <AIReview deckId={deck.id} />
        </div>
        <CardStacks cards={analysis.cards} keywords={analysis.keywords} mode={mode} view={view} size={size} selectedId={selected} onSelect={selectCard} />
        <SidePanel
          deck={deck}
          byId={byId}
          selected={selectedCard}
          panel={panel}
          onPanel={setPanel}
          onSelect={selectCard}
          saving={targetSaving}
          error={targetError}
          onTarget={saveTarget}
        />
      </div>
    </div>
  );
}
