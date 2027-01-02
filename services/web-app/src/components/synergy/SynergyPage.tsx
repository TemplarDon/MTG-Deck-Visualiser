"use client";
/**
 * The Synergy workspace: header, the view tabs, and the context bar that carries the keyword and card
 * between views. The view and both selections live in the URL, so links and Back work.
 */
import { useMemo, useRef } from "react";
import type { KeyboardEvent } from "react";
import { useParams, usePathname, useRouter, useSearchParams } from "next/navigation";
import { api } from "@/api/client";
import type { DeckDetail } from "@/api/client";
import { AiKeywordTag, ErrorState, isAiKeyword, useAsync } from "@/components/ui";
import { FocusView } from "./FocusView";
import { BalanceView } from "./BalanceView";
import { ThemesView } from "./ThemesView";
import { buildModel, defaultCard, defaultKeyword, keywordOf } from "./model";
import { LabView } from "./lab/LabView";
import { queryHref, readQuery, type SynergyQuery, type View } from "./query";
import styles from "./synergy.module.css";
import { registerCards } from "@/components/ui/cardRegistry";
import { useRememberPips } from "@/components/ui/deckTint";

const TABS: { view: View; label: string; sub: string }[] = [
  { view: "balance", label: "Balance", sub: "Enablers and payoffs" },
  { view: "themes", label: "Themes", sub: "Cards per theme" },
  { view: "focus", label: "Focus", sub: "One card's partners" },
  { view: "lab", label: "Graph lab", sub: "Experimental force graph" },
];

export function SynergyPage() {
  const { id } = useParams<{ id: string }>();
  const deckId = Number(id);
  const deck = useAsync(() => api.getDeck(deckId), `deck-${deckId}`);
  useRememberPips(deckId, deck.data?.analysis.stats.pips);

  if (deck.error) {
    return (
      <div className="page">
        <ErrorState error={deck.error} onRetry={deck.reload} title="Couldn't load this deck" />
      </div>
    );
  }
  if (!deck.data) {
    return (
      <div className="page" aria-busy="true">
        <div className={`skel ${styles.skeletonSmall}`} style={{ width: 280, height: 36 }} />
        <div className={`skel ${styles.skeletonSmall}`} style={{ marginTop: 16, height: 48 }} />
        <div className={`skel ${styles.skeleton}`} style={{ marginTop: 16 }} />
      </div>
    );
  }
  return <Workspace deck={deck.data} deckId={deckId} />;
}

function Workspace({ deck, deckId }: { deck: DeckDetail; deckId: number }) {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const raw = readQuery(searchParams);
  const model = useMemo(() => buildModel(deck.analysis), [deck]);
  registerCards(deck.analysis.cards);
  const tabRefs = useRef<(HTMLButtonElement | null)[]>([]);

  // Unknown ids in the URL fall back to the defaults, so every view always has something to show.
  const kw = raw.kw && model.keywordById.has(raw.kw) ? raw.kw : defaultKeyword(model);
  const card = raw.card && model.cardById.has(raw.card) ? raw.card : defaultCard(model);
  const current: SynergyQuery = { view: raw.view, kw, card };
  const urlKey = searchParams.toString();
  // The last query this page pushed, and the URL it was pushed from. router.push commits later (a transition,
  // slow on a cold server), so a second click before then must build on the pushed query, not the rendered one,
  // or it drops the first pick. Once the URL changes (the push landed, or Back), the rendered query wins again.
  const pending = useRef<{ from: string; q: SynergyQuery } | null>(null);

  /** Moves to another view or selection. Writes the resolved values, so the URL always names what is shown. */
  function go(patch: Partial<SynergyQuery>) {
    const base = pending.current?.from === urlKey ? pending.current.q : current;
    const next = { ...base, ...patch };
    pending.current = { from: urlKey, q: next };
    router.push(queryHref(pathname ?? `/decks/${deckId}/synergy`, next), { scroll: false });
  }

  function onTabKey(e: KeyboardEvent<HTMLButtonElement>, index: number) {
    const last = TABS.length - 1;
    let next: number | null = null;
    if (e.key === "ArrowRight") next = index === last ? 0 : index + 1;
    else if (e.key === "ArrowLeft") next = index === 0 ? last : index - 1;
    else if (e.key === "Home") next = 0;
    else if (e.key === "End") next = last;
    if (next === null) return;
    e.preventDefault();
    tabRefs.current[next]?.focus();
    go({ view: TABS[next].view });
  }

  const kwDef = keywordOf(model, kw);
  const cardRow = model.cardById.get(card);
  const stats = model.analysis.stats;
  // The view that explains the keyword: Themes when it is a theme, otherwise the graph with every keyword.
  const kwView: View = model.analysis.themes.themes.some((t) => t.keyword === kw) ? "themes" : "lab";

  return (
    <div className="page-wide">
      <div className={styles.header}>
        <div>
          <h1 className={styles.title}>Synergy</h1>
          <p className={styles.statLine}>
            {model.linkedCount} of {stats.nonlands} spells feed the engine · {model.pairCount} card links from{" "}
            {model.pairs.length} keyword rules
          </p>
        </div>
        <div role="tablist" aria-label="Synergy views" className={styles.tablist}>
          {TABS.map((t, i) => {
            const on = t.view === raw.view;
            return (
              <button
                key={t.view}
                ref={(el) => {
                  tabRefs.current[i] = el;
                }}
                type="button"
                role="tab"
                id={`synergy-tab-${t.view}`}
                aria-selected={on}
                aria-controls="synergy-panel"
                tabIndex={on ? 0 : -1}
                className={`${styles.tab} ${on ? styles.tabSelected : ""}`}
                onClick={() => go({ view: t.view })}
                onKeyDown={(e) => onTabKey(e, i)}
              >
                <span style={{ fontWeight: 600 }}>{t.label}</span>
                <span className={styles.tabSub}>{t.sub}</span>
              </button>
            );
          })}
        </div>
      </div>

      {raw.view === "balance" ? null : (
        <div className={styles.context} aria-live="polite">
          <span className="muted">Jump to</span>
          <button
            type="button"
            className={`${styles.chip} ${styles.kwChip}`}
            style={{ background: kwDef.color }}
            onClick={() => go({ view: kwView })}
          >
            Keyword: {kwDef.name}
            {isAiKeyword(kwDef) ? <AiKeywordTag /> : null}
          </button>
          <button type="button" className={`${styles.chip} ${styles.cardChip}`} onClick={() => go({ view: "focus" })}>
            Card: {cardRow?.name ?? ""} <span className={styles.score}>{cardRow?.score ?? 0}</span>
          </button>
          <span className="muted">{stats.total_cards} cards in the deck. Pick a chip to open the view that explains it.</span>
        </div>
      )}

      <div id="synergy-panel" role="tabpanel" aria-labelledby={`synergy-tab-${raw.view}`}>
        {raw.view === "balance" ? (
          <BalanceView
            deckId={deckId}
            model={model}
            kw={raw.kw ?? kw} // a row can be about a keyword no deck card has, which the model does not know
            onKeyword={(id) => go({ kw: id })}
            onCard={(id) => go({ view: "focus", card: id })}
          />
        ) : null}
        {raw.view === "themes" ? (
          <ThemesView
            model={model}
            kw={kw}
            card={card}
            picked={raw.card === card}
            onHub={(id) => go({ kw: id })}
            onCard={(id) => go({ card: id })}
            onFocus={() => go({ view: "focus" })}
          />
        ) : null}
        {raw.view === "lab" ? (
          <LabView
            model={model}
            kw={kw}
            card={card}
            onCard={(id) => go({ card: id })}
            onKeyword={(id) => go({ kw: id })}
          />
        ) : null}
        {raw.view === "focus" ? (
          <FocusView
            deckId={deckId}
            model={model}
            card={card}
            onCard={(id) => go({ card: id })}
            onKeyword={(id) => go({ kw: id })}
          />
        ) : null}
      </div>
    </div>
  );
}
