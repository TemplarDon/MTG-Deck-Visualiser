"use client";

import Link from "next/link";
import { api, ApiError } from "@/api/client";
import type { AnalysedCard, CardInsight as Insight, DeckDetail } from "@/api/client";
import { Badge, ErrorState, ManaCost, useAsync } from "@/components/ui";
import { cardsById } from "@/components/deck/model";
import { boardLabel } from "./labels";
import { InsightPartners } from "./InsightPartners";
import { InsightTags } from "./InsightTags";
import s from "./insight.module.css";
import { DeckNote } from "@/components/ai/DeckNote";
import { RecheckCardAI } from "@/components/ai/RecheckCardAI";
import { useDeckNotes } from "@/components/ai/useDeckNotes";
import { registerCards } from "@/components/ui/cardRegistry";
import { CardText } from "@/components/ui/CardText";
import { TiltCard } from "@/components/ui/TiltCard";
import { largeCardImage } from "@/components/ui/cardImage";
import { useRememberPips } from "@/components/ui/deckTint";

/** Read-only insight for one card in one deck: loads the card and the deck, then shows the sections. */
export function CardInsight({ deckId, oracleId }: { deckId: number; oracleId: string }) {
  const insight = useAsync(() => api.getCardInsight(deckId, oracleId), `insight-${deckId}-${oracleId}`);
  const deck = useAsync(() => api.getDeck(deckId), `deck-${deckId}`);
  useRememberPips(deckId, deck.data?.analysis.stats.pips);

  if (insight.error instanceof ApiError && insight.error.status === 404) {
    return (
      <div className="page-wide">
        <Link href={`/decks/${deckId}`}>← Deck</Link>
        <div className={s.notFound}>
          <p>{"This card isn't in this deck."}</p>
          <Link href={`/decks/${deckId}`}>Back to the deck</Link>
        </div>
      </div>
    );
  }

  const error = insight.error ?? deck.error;
  if (error) {
    return (
      <div className="page-wide">
        <Link href={`/decks/${deckId}`}>← Deck</Link>
        <ErrorState
          error={error}
          title="Couldn't load this card"
          onRetry={() => {
            insight.reload();
            deck.reload();
          }}
        />
      </div>
    );
  }

  if (!insight.data || !deck.data) {
    return (
      <div className="page-wide" aria-busy="true" aria-label="Loading card">
        <Link href={`/decks/${deckId}`}>← Deck</Link>
        <div className={s.layout} style={{ marginTop: 20 }}>
          <div className="skel" style={{ height: 480 }} />
          <div>
            <div className="skel" style={{ height: 40, width: 320, marginBottom: 16 }} />
            <div className="skel" style={{ height: 120 }} />
          </div>
        </div>
      </div>
    );
  }

  return (
    <Loaded
      deckId={deckId}
      oracleId={oracleId}
      insight={insight.data}
      deck={deck.data}
      onRecheckDone={() => {
        insight.reload();
        deck.reload();
      }}
    />
  );
}

/** The page body once both requests have answered. */
function Loaded({
  deckId,
  oracleId,
  insight,
  deck,
  onRecheckDone,
}: {
  deckId: number;
  oracleId: string;
  insight: Insight;
  deck: DeckDetail;
  onRecheckDone: () => void;
}) {
  const { card, in_deck: inDeck, ai } = insight;
  const notes = useDeckNotes(deckId);
  const engine = inDeck.engine_reason;
  const keywords = new Map(deck.analysis.keywords.map((k) => [k.id, k] as const));
  const byId = cardsById(deck.analysis.cards);
  registerCards(deck.analysis.cards);
  const art = largeCardImage(card.image_uris);
  const aiOff = deck.ai?.state === "off";
  const spells = deck.analysis.cards.filter((c) => c.board !== "maybe" && c.group !== "Land");
  const rank = 1 + spells.filter((c) => c.links > inDeck.links).length;
  const best = spells.reduce<AnalysedCard | null>((m, c) => (!m || c.links > m.links ? c : m), null);
  const showNote = ai !== undefined || !aiOff;

  return (
    <div className="page-wide">
      <div className={s.topRow}>
        <Link href={`/decks/${deckId}`}>← Back to deck</Link>
        {inDeck.board === "maybe" ? null : (
          <Link href={`/decks/${deckId}/synergy?view=focus&card=${encodeURIComponent(oracleId)}`}>Open in focus graph →</Link>
        )}
      </div>

      <div className={s.layout}>
        <aside className={s.side} aria-label="Card">
          {art ? (
            <TiltCard className={s.artBox} faceClassName={s.artFace}>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img className={`cardback ${s.art}`} src={art} alt={card.name} loading="lazy" />
            </TiltCard>
          ) : null}
          {card.mana_cost ? <p className={s.mana}><ManaCost cost={card.mana_cost} /></p> : null}
          <p className={s.typeLine}>{card.type_line}</p>
          {card.oracle_text ? <p className={s.oracle}>{card.oracle_text}</p> : null}
          {inDeck.board === "maybe" ? (
            <p className={s.statNote}>Maybeboard or sideboard: not part of the deck, so it has no score, links or rank.</p>
          ) : (
            <div className={s.statCard}>
              <div className={s.statRow}>
                <div>
                  <div className={s.statLabel}>Synergy</div>
                  <div className={`${s.statValue} ${s.statAccent}`}>{inDeck.score}</div>
                </div>
                <div>
                  <div className={s.statLabel}>Links</div>
                  <div className={s.statValue}>{inDeck.links}</div>
                </div>
                <div>
                  <div className={s.statLabel}>Rank</div>
                  <div className={s.statValue}>
                    {rank}
                    <span className={s.statLabel}>/{spells.length}</span>
                  </div>
                </div>
              </div>
              <p className={s.statNote}>
                Calculated, not AI: the score adds up the pair strengths of its 5 strongest partners, relative to{" "}
                {best ? <CardText text={`${best.name}, the best card in the deck`} /> : "the best card in the deck"}.
              </p>
            </div>
          )}
        </aside>

        <div className={s.main}>
          <h1 className={s.name}>{card.name}</h1>
          <p className={s.meta}>
            {inDeck.group} · {boardLabel(inDeck.board)} · {deck.name}
          </p>
          {inDeck.badges.length > 0 ? (
            <div className={s.badges}>
              {inDeck.badges.map((b) => (
                <Badge key={b} kind={b} />
              ))}
            </div>
          ) : null}

          <RecheckCardAI deckId={deckId} oracleId={oracleId} onDone={onRecheckDone} className={s.recheck} />

          {showNote ? (
            <section className={s.section} aria-labelledby="insight-what">
              <h2 id="insight-what" className={s.heading}>
                What it does
              </h2>
              {ai?.note ? (
                <>
                  <p className={s.noteLabel}>AI note{ai.model ? ` · ${ai.model}` : ""}</p>
                  <p className={s.note}>
                    <CardText text={ai.note} />
                  </p>
                </>
              ) : (
                <p className={s.muted}>No AI note yet.</p>
              )}
            </section>
          ) : null}

          {inDeck.board !== "maybe" && notes && notes.status !== "off" ? (
            <section className={s.section} aria-labelledby="insight-here">
              <h2 id="insight-here" className={s.heading}>
                In this deck
              </h2>
              <p className={s.noteLabel}>AI note</p>
              <DeckNote notes={notes} oracleId={oracleId} className={s.note} mutedClassName={s.muted} />
            </section>
          ) : null}

          {engine ? (
            <section className={s.section} aria-labelledby="insight-engine">
              <h2 id="insight-engine" className={s.heading}>
                {inDeck.engine ? "Engine piece" : "One-shot"}
              </h2>
              <p className={s.note}>{engine.label}</p>
              {engine.match ? (
                <p className={s.noteLabel}>
                  {engine.decided_by === "oracle_tag" ? "Scryfall tag" : engine.decided_by === "card_type" ? "Card type" : "Rules text"}
                  : {engine.match}
                </p>
              ) : null}
            </section>
          ) : null}

          <section className={s.section} aria-labelledby="insight-tags">
            <h2 id="insight-tags" className={s.heading}>
              Keyword tags
            </h2>
            <InsightTags tags={insight.tags} removed={insight.removed_by_ai ?? []} keywords={keywords} />
          </section>

          {insight.partners.length > 0 ? (
            <section className={s.section} aria-labelledby="insight-partners">
              <h2 id="insight-partners" className={s.heading}>
                Works with
              </h2>
              <p className={s.partnersNote}>
                {insight.partners.length} cards work with {card.name}, strongest pair first. The number is the pair
                strength (0-100, 100 for a known combo), calculated by fixed rules, not by AI.
              </p>
              <InsightPartners deckId={deckId} cardName={card.name} partners={insight.partners} keywords={keywords} />
            </section>
          ) : null}

          {insight.combos.length > 0 ? (
            <section className={s.section} aria-labelledby="insight-combos">
              <h2 id="insight-combos" className={s.heading}>
                Combos
              </h2>
              <ul className={s.combos}>
                {insight.combos.map((c) => (
                  <li key={c.id} className={s.combo}>
                    <p className={s.comboCards}>
                      {c.oracle_ids.map((id, i) => {
                        const other = byId.get(id);
                        return (
                          <span key={id}>
                            {other ? (
                              <Link href={`/decks/${deckId}/cards/${encodeURIComponent(id)}`} data-card={id}>
                                {other.name}
                              </Link>
                            ) : (
                              <span className={s.muted}>Card outside this deck</span>
                            )}
                            {i < c.oracle_ids.length - 1 ? " + " : ""}
                          </span>
                        );
                      })}
                    </p>
                    {c.produces.length > 0 ? <p className={s.muted}>Produces: {c.produces.join(", ")}</p> : null}
                  </li>
                ))}
              </ul>
            </section>
          ) : null}

          {insight.bracket_notes.length > 0 ? (
            <section className={s.section} aria-labelledby="insight-bracket">
              <h2 id="insight-bracket" className={s.heading}>
                Bracket
              </h2>
              {insight.bracket_notes.map((note) => (
                <p key={note} className={s.note}>
                  <CardText text={note} />
                </p>
              ))}
            </section>
          ) : null}
        </div>
      </div>
    </div>
  );
}
