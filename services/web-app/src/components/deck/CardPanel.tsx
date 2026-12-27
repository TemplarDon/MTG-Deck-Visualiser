import Link from "next/link";
import type { AnalysedCard, DeckAnalysis } from "@/api/client";
import { Badge, KeywordBadge } from "@/components/ui";
import { strengthLabel } from "@/components/synergy/strength";
import { bracketReasons, linkCounts, strongestPartners } from "./model";
import ai from "./ai.module.css";
import { DeckNote } from "@/components/ai/DeckNote";
import type { DeckNotes } from "@/api/client";
import s from "./deck.module.css";
import { TiltCard } from "@/components/ui/TiltCard";
import { fullCardImage } from "@/components/ui/cardImage";

/** Where a tag came from, in the words the Card insight page uses too. */
const SOURCE_LABEL: Record<string, string> = {
  regex: "Rules text",
  oracle_tag: "Scryfall tag",
  type: "Card type",
  ai: "AI",
};

/** Side panel for the selected card: score, bracket reasons, links by keyword, tags and partners. */
export function CardPanel({
  deckId,
  card,
  analysis,
  byId,
  onSelect,
  notes,
}: {
  deckId: number;
  card: AnalysedCard | undefined;
  analysis: DeckAnalysis;
  byId: Map<string, AnalysedCard>;
  onSelect: (oracleId: string) => void;
  notes?: DeckNotes;
}) {
  if (!card) {
    return <p className={s.text}>Select a card in the stacks to see its synergy, tags and strongest partners.</p>;
  }
  const keywords = new Map(analysis.keywords.map((k) => [k.id, k] as const));
  const links = linkCounts(card.oracle_id, analysis.edges);
  const partners = strongestPartners(card.oracle_id, analysis.edges, byId);
  const reasons = bracketReasons(card, analysis.bracket.rules);
  const bigArt = fullCardImage(card.image_uris);

  return (
    <div className={s.section}>
      <div>
        <div className={s.cardKicker}>{card.group}</div>
        <h2 className={s.cardName}>{card.name}</h2>
        <div className={s.cardType}>{card.type_line}</div>
      </div>

      {bigArt ? (
        <TiltCard className={s.bigArtBox} faceClassName={s.bigArtFace}>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img className={`cardback ${s.bigArt}`} src={bigArt} alt={card.name} loading="lazy" />
        </TiltCard>
      ) : null}

      {card.badges.length > 0 ? (
        <div className={s.section}>
          <div className={s.barRow}>
            {card.badges.map((b) => (
              <Badge key={b} kind={b} />
            ))}
          </div>
          {reasons.map((r) => (
            <p key={r} className={s.reason}>
              {r}
            </p>
          ))}
        </div>
      ) : null}

      {card.board !== "maybe" && notes && notes.status !== "off" ? (
        <div className={s.section}>
          <div className={s.sectionTitle}>In this deck · AI note</div>
          <DeckNote notes={notes} oracleId={card.oracle_id} className={s.text} mutedClassName={ai.muted} />
        </div>
      ) : null}

      {card.board === "maybe" ? (
        <p className={s.text}>Maybeboard or sideboard: not part of the deck, so it has no score or links.</p>
      ) : (
        <>
        <div className={s.section}>
          <div className={s.spread}>
            <span className={s.sectionLabel}>Synergy score</span>
            <span className={s.powerNum} data-testid="synergy-score">
              {card.score}
            </span>
          </div>
          <div className={s.barTrack}>
            <span className={s.barFill} style={{ width: `${card.score}%` }} />
          </div>
        </div>

        <div className={s.section}>
          <div className={s.sectionTitle}>Links by keyword</div>
          {links.length === 0 ? (
            <p className={s.text}>No links to other cards.</p>
          ) : (
            links.map((l) => {
              const def = keywords.get(l.keyword);
              return (
                <div key={l.keyword} className={s.kwRow}>
                  {def ? <KeywordBadge keyword={def} /> : <span>{l.keyword}</span>}
                  <span className={s.kwCount}>{l.count}</span>
                </div>
              );
            })
          )}
        </div>

        </>
      )}

      <div className={s.section}>
        <div className={s.sectionTitle}>Keyword tags</div>
        {card.tags.length === 0 ? (
          <p className={s.text}>No keyword tags</p>
        ) : (
          <div className={ai.tagList}>
            {card.tags.map((t) => {
              const def = keywords.get(t.keyword);
              return (
                <div key={`${t.keyword}-${t.role}-${t.source}`} className={ai.tagItem}>
                  <span className={s.tag}>
                    {def ? <KeywordBadge keyword={def} /> : <span>{t.keyword}</span>}
                    <span className={s.role}>{t.role}</span>
                    <span className={`${ai.source} ${t.source === "ai" ? ai.sourceAi : ""}`}>
                      {SOURCE_LABEL[t.source] ?? t.source}
                    </span>
                  </span>
                  {t.source === "ai" && t.reason ? <p className={ai.muted}>{t.reason}</p> : null}
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className={s.section}>
        <div className={s.sectionTitle}>Strongest partners</div>
        {partners.length === 0 ? (
          <p className={s.text}>No linked cards.</p>
        ) : (
          <div className={s.chips}>
            {partners.map((p) => (
              <button
                key={p.card.oracle_id}
                type="button"
                className={s.nameChip}
                onClick={() => onSelect(p.card.oracle_id)}
                title={p.strength != null ? strengthLabel(p) : undefined}
              >
                <span data-card={p.card.oracle_id}>{p.card.name}</span>
                {p.strength != null ? <span className={s.chipStrength}>{p.combo ? "Combo" : p.strength}</span> : null}
              </button>
            ))}
          </div>
        )}
        <div className={ai.linkRow}>
          {card.board === "maybe" ? null : (
            <Link
              className={s.focusLink}
              href={`/decks/${deckId}/synergy?view=focus&card=${encodeURIComponent(card.oracle_id)}`}
            >
              Focus graph →
            </Link>
          )}
          <Link className={ai.insightLink} href={`/decks/${deckId}/cards/${encodeURIComponent(card.oracle_id)}`}>
            Card insight →
          </Link>
        </div>
      </div>
    </div>
  );
}
