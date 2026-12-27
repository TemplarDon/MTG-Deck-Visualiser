"use client";
/**
 * Balance: the enablers and payoffs of each part of the deck's main themes, one block per card, and cards to add to
 * either side. It shows counts only: whether a side is short is the player's call. The counts load first; the cards
 * to add take a few seconds and follow. Trial cards are shared with the Suggestions page.
 */
import Link from "next/link";
import { useState } from "react";
import { api } from "@/api/client";
import type { Balance, BalanceCards } from "@/api/client";
import { AiKeywordTag, ErrorState, KeywordInfo, isAiKeyword, useAsync } from "@/components/ui";
import { registerCards } from "@/components/ui/cardRegistry";
import { useTrial } from "@/components/suggestions/useTrial";
import { keywordOf, linkStrengths, type SynergyModel } from "./model";
import s from "./balance.module.css";
import { fullCardImage } from "@/components/ui/cardImage";

type Row = Balance["rows"][number];
type Side = "enabler" | "payoff";
const SIDES: { side: Side; label: string }[] = [
  { side: "enabler", label: "Enablers" },
  { side: "payoff", label: "Payoffs" },
];
/** Cards to add shown before "Show all". */
const FEW = 3;

const deckIds = (row: Row, side: Side) => (side === "enabler" ? row.enabler_ids : row.payoff_ids);

type Props = {
  deckId: number;
  model: SynergyModel;
  /** The selected keyword id. One without a row falls back to the first row. */
  kw: string;
  onKeyword: (id: string) => void;
  /** Opens a deck card in Focus. */
  onCard: (id: string) => void;
};

export function BalanceView({ deckId, model, kw, onKeyword, onCard }: Props) {
  const trial = useTrial(deckId, model.analysis.cards);
  const balance = useAsync(() => api.getBalance(deckId), `balance-${deckId}`);
  // Asked once: cards tried later are picked from this answer, so what they fit is already known.
  const cards = useAsync(
    () => api.getBalanceCards(deckId, trial.trial.add.map((c) => c.oracle_id)),
    `balance-cards-${deckId}`,
  );
  if (cards.data) registerCards(cards.data.cards);

  if (balance.error) {
    return <ErrorState error={balance.error} onRetry={balance.reload} title="Couldn't load the balance" />;
  }
  if (!balance.data) return <div className="skel" style={{ height: 360 }} role="status" aria-label="Loading the balance" />;
  const { rows, not_compared: notCompared } = balance.data;
  if (!rows.length) {
    return <p className={s.note}>This deck has no theme with separate enablers and payoffs, so there is nothing to compare.</p>;
  }

  const selected = rows.find((r) => r.keyword === kw) ?? rows[0];
  const adding = new Set(trial.trial.add.map((c) => c.oracle_id));
  const added = (row: Row, side: Side) =>
    (cards.data?.cards ?? []).filter(
      (c) => adding.has(c.oracle_id) && (side === "enabler" ? c.enabler_of : c.payoff_of).includes(row.keyword),
    ).length;
  const trialCount = trial.trial.add.length + trial.trial.cut.length;

  return (
    <div className={s.split}>
      <div className={s.main}>
        <div className={s.cols} aria-hidden="true">
          <span>Biggest theme first</span>
          <span><b>Enablers</b> set it up</span>
          <span><b>Payoffs</b> reward it</span>
        </div>
        <div role="group" aria-label="Themes" className={s.rows}>
          {rows.map((row) => (
            <button
              key={row.keyword}
              type="button"
              className={s.row}
              aria-pressed={row === selected}
              onClick={() => onKeyword(row.keyword)}
            >
              <span>
                <span className={s.rowTitle}>
                  {row.title}
                  {isAiKeyword(keywordOf(model, row.keyword)) ? <AiKeywordTag /> : null}
                </span>
                <span className={s.small}>{row.theme === row.title ? "Main theme" : row.theme}</span>
              </span>
              {SIDES.map(({ side, label }) => (
                <Count
                  key={side}
                  label={label}
                  kept={deckIds(row, side).filter((id) => !trial.has("cut", id)).length}
                  total={deckIds(row, side).length}
                  added={added(row, side)}
                />
              ))}
            </button>
          ))}
        </div>
        <div className={s.key}>
          <span><i className={s.pip} />a card in the deck</span>
          <span><i className={`${s.pip} ${s.pipAdd}`} />a card you are trying</span>
          <span><i className={`${s.pip} ${s.pipCut}`} />a card you are trying without</span>
        </div>
        {notCompared.length ? (
          <p className={s.small}>Not compared: {notCompared.join(", ")}. The rules have no separate enablers and payoffs there.</p>
        ) : null}
        {trialCount ? (
          <div className={s.trial}>
            <span>
              {trialCount} {trialCount === 1 ? "card" : "cards"} on your trial list. Your saved deck is not changed.
            </span>
            <Link href={`/decks/${deckId}/suggestions#trial-list`} className={s.primary}>See before and after</Link>
          </div>
        ) : null}
      </div>
      <Panel key={deckId} row={selected} model={model} cards={cards} trial={trial} onCard={onCard} />
    </div>
  );
}

/** One side of a row: the number of cards, what the trial changes, and a block for each card. */
function Count({ label, kept, total, added }: { label: string; kept: number; total: number; added: number }) {
  const cut = total - kept;
  return (
    <span>
      <span className="visually-hidden">{`${label}: `}</span>
      <span className={s.count}>
        {total}
        {added ? <span className={s.plus}> +{added}</span> : null}
        {cut ? <span className={s.minus}> −{cut}</span> : null}
      </span>
      <span className={s.pips} aria-hidden="true">
        {Array.from({ length: total + added }, (_, i) => (
          <i key={i} className={`${s.pip} ${i >= total ? s.pipAdd : i >= kept ? s.pipCut : ""}`} />
        ))}
      </span>
    </span>
  );
}

function Panel({
  row,
  model,
  cards,
  trial,
  onCard,
}: {
  row: Row;
  model: SynergyModel;
  cards: { data?: BalanceCards; error?: unknown; reload: () => void };
  trial: ReturnType<typeof useTrial>;
  onCard: (id: string) => void;
}) {
  // The side stays chosen from row to row; a long list closes again.
  const [side, setSide] = useState<Side>("enabler");
  const [openList, setOpenList] = useState("");
  const listKey = `${row.keyword}-${side}`;
  const all = openList === listKey;

  const offered = cards.data?.rows.find((r) => r.keyword === row.keyword);
  const ids = (side === "enabler" ? offered?.enabler_ids : offered?.payoff_ids) ?? [];
  const byId = new Map(cards.data?.cards.map((c) => [c.oracle_id, c]));
  const cut = new Set(cards.data?.cut_ids);
  const strengths = {
    enabler: linkStrengths(model, row.enabler_ids, row.payoff_ids),
    payoff: linkStrengths(model, row.payoff_ids, row.enabler_ids),
  };

  return (
    <aside className={s.panel} aria-label={row.title}>
      <div>
        <div className={s.titleLine}>
          <h2 className={s.panelTitle}>{row.title}</h2>
          {model.keywordById.has(row.keyword) ? <KeywordInfo keyword={keywordOf(model, row.keyword)} /> : null}
        </div>
        <p className={s.say}><b>Enablers:</b> {row.enabler_words}.</p>
        <p className={s.say}><b>Payoffs:</b> {row.payoff_words}.</p>
      </div>

      <section aria-label="Cards to add">
        <div className={s.head}>
          <h3>Cards to add</h3>
          {ids.length > FEW ? (
            <button type="button" className={s.link} aria-expanded={all} onClick={() => setOpenList(all ? "" : listKey)}>
              {all ? "Show fewer" : `Show all ${ids.length}`}
            </button>
          ) : null}
        </div>
        <div role="group" aria-label="Side to add to" className={s.pick}>
          {SIDES.map((x) => (
            <button key={x.side} type="button" aria-pressed={side === x.side} onClick={() => setSide(x.side)}>{x.label}</button>
          ))}
        </div>
        {cards.error ? (
          <ErrorState error={cards.error} onRetry={cards.reload} title="Couldn't load cards to add" />
        ) : !cards.data ? (
          <div className="skel" style={{ height: 250, marginTop: 12 }} role="status" aria-label="Finding cards to add" />
        ) : ids.length ? (
          <div className={s.adds}>
            {ids.slice(0, all ? undefined : FEW).map((id) => {
              const card = byId.get(id)!;
              const on = trial.has("add", id);
              return (
                <article key={id} className={s.tile} aria-label={card.name}>
                  <a href={`https://scryfall.com/search?q=oracleid%3A${id}`} target="_blank" rel="noreferrer" data-card={id} aria-label={`${card.name} on Scryfall`}>
                    {fullCardImage(card.image_uris) ? (
                      // eslint-disable-next-line @next/next/no-img-element
                      <img className={`cardback ${s.art}`} src={fullCardImage(card.image_uris)} alt="" width={488} height={680} loading="lazy" />
                    ) : (
                      <span className={`cardback ${s.art}`} />
                    )}
                  </a>
                  <span className={s.name}>{card.name}</span>
                  <button
                    type="button"
                    className={s.try}
                    aria-pressed={on}
                    aria-label={`Add ${card.name} on the trial list`}
                    onClick={() => trial.toggle("add", card)}
                  >
                    {on ? "✓ On trial" : "Try adding"}
                  </button>
                </article>
              );
            })}
          </div>
        ) : (
          <p className={s.small}>No {side}s found for this theme.</p>
        )}
      </section>

      <div className={s.sides}>
        {SIDES.map((x) => {
          const mine = deckIds(row, x.side);
          const strength = strengths[x.side];
          const sorted = mine
            .map((id) => ({ id, name: model.cardById.get(id)?.name ?? id }))
            .sort((a, b) => (strength.get(b.id) ?? 0) - (strength.get(a.id) ?? 0) || a.name.localeCompare(b.name));
          return (
            <section key={x.side} aria-label={`${x.label} in the deck`}>
              <h3>{x.label} <span className={s.small}>{mine.length}</span></h3>
              <div className={s.list}>
                {sorted.length ? null : <p className={s.small}>None in the deck.</p>}
                {sorted.map(({ id, name }) => (
                  <button key={id} type="button" className={s.card} data-card={id} title="Open in Focus" onClick={() => onCard(id)}>
                    <span className={s.cardLine}>
                      <span className={trial.has("cut", id) ? `${s.cardName} ${s.out}` : s.cardName}>{name}</span>
                      {strength.has(id) ? <span className={s.strength}>{strength.get(id)}</span> : null}
                    </span>
                    {cut.has(id) ? <span className={s.onCutList}>On the cut list</span> : null}
                  </button>
                ))}
              </div>
            </section>
          );
        })}
      </div>
      {strengths.enabler.size + strengths.payoff.size ? (
        <p className={s.small}>The number is how strongly a card links to the other side, 0 to 100. Strongest first.</p>
      ) : null}
    </aside>
  );
}
